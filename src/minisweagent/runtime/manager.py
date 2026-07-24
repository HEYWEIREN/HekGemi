"""Thread orchestration and turn execution independent of any client surface."""

import subprocess
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from minisweagent.codex_input import UserInput, UserInputValue, normalize_user_input
from minisweagent.runtime.client_state import ThreadViewState
from minisweagent.runtime.store import ThreadStore
from minisweagent.runtime.types import Event, Thread, ThreadStatus, Turn, TurnKind, TurnStatus, new_id
from minisweagent.telemetry import span

RESERVED_RESPONSES_METADATA = {
    "installation_id",
    "session_id",
    "thread_id",
    "turn_id",
    "window_id",
    "request_kind",
    "compaction",
    "turn_started_at_unix_ms",
    "forked_from_thread_id",
    "parent_thread_id",
    "subagent_kind",
    "thread_source",
    "sandbox",
    "workspaces",
    "x-codex-installation-id",
    "x-codex-parent-thread-id",
    "x-codex-turn-metadata",
    "x-codex-window-id",
    "x-openai-subagent",
}


def _additional_context(value: Any) -> dict[str, dict[str, str]]:
    value = value or {}
    if not isinstance(value, dict) or not all(
        isinstance(key, str)
        and isinstance(entry, dict)
        and isinstance(entry.get("value"), str)
        and entry.get("kind") in {"untrusted", "application"}
        for key, entry in value.items()
    ):
        raise ValueError("additionalContext must map strings to {value, kind} entries")
    return value


def _responses_metadata(value: Any) -> dict[str, str]:
    value = value or {}
    if not isinstance(value, dict) or not all(
        isinstance(key, str) and isinstance(item, str) for key, item in value.items()
    ):
        raise ValueError("responsesapiClientMetadata must map strings to strings")
    if reserved := sorted(value.keys() & RESERVED_RESPONSES_METADATA):
        raise ValueError(f"Reserved responsesapiClientMetadata: {', '.join(reserved)}")
    return value


def _client_user_message_id(value: Any) -> str | None:
    if value is not None and not isinstance(value, str):
        raise ValueError("clientUserMessageId must be a string")
    return value


@dataclass(frozen=True)
class TurnOutcome:
    output: str
    usage: dict[str, Any] = field(default_factory=dict)
    status: TurnStatus = TurnStatus.COMPLETED
    error: str = ""
    final_item_emitted: bool = False


class TurnExecutor(Protocol):
    def __call__(
        self,
        thread: Thread,
        turn: Turn,
        user_input: UserInput,
        emit: Callable[[str, dict[str, Any]], Event],
        cancelled: threading.Event,
    ) -> TurnOutcome: ...


class ThreadManager:
    def __init__(self, store: ThreadStore, executor: TurnExecutor | None = None):
        self.store = store
        self.executor = executor
        self._workers: dict[str, threading.Thread] = {}
        self._cancellations: dict[str, threading.Event] = {}
        self.approvals = None
        with span("hekgemi.recovery"):
            self.store.recover_interrupted()

    def create_thread(self, cwd: Path, **kwargs) -> Thread:
        return self.store.create_thread(cwd, **kwargs)

    def read_thread(self, thread_id: str, *, include_turns: bool = False, include_items: bool = False) -> dict:
        result: dict[str, Any] = {"thread": self.store.get_thread(thread_id).to_dict()}
        usage: dict[str, Any] = {}
        for turn in self.store.turns(thread_id):
            self._add_usage(usage, turn.usage)
        result["usage"] = usage
        if include_turns:
            result["turns"] = [turn.to_dict() for turn in self.store.turns(thread_id)]
        if include_items:
            view = ThreadViewState()
            for event in self.store.events(thread_id):
                view.apply_event(event.to_dict())
            result["items"] = [item.to_dict() for item in view.visible_items()]
        return result

    @staticmethod
    def _add_usage(total: dict[str, Any], usage: dict[str, Any]) -> None:
        for key, value in usage.items():
            if isinstance(value, dict):
                nested = total.setdefault(key, {})
                if isinstance(nested, dict):
                    ThreadManager._add_usage(nested, value)
            elif isinstance(value, (int, float)) and not isinstance(value, bool):
                total[key] = total.get(key, 0) + value

    def list_threads(self, **kwargs) -> list[dict]:
        return [thread.to_dict() for thread in self.store.list_threads(**kwargs)]

    def start_turn(
        self,
        thread_id: str,
        user_input: UserInputValue,
        *,
        background: bool = True,
        kind: TurnKind = TurnKind.REGULAR,
        display_input: UserInputValue | None = None,
        context_overrides: dict[str, Any] | None = None,
    ) -> Turn:
        user_input = normalize_user_input(user_input)
        turn_options: dict[str, Any] = {}
        client_user_message_id = None
        if context_overrides:
            _, turn_options, client_user_message_id = self._apply_turn_context(
                thread_id, context_overrides
            )
        turn = self.store.start_turn(
            thread_id,
            normalize_user_input(display_input) if display_input is not None else user_input,
            kind=kind,
            turn_options=turn_options,
            client_user_message_id=client_user_message_id,
        )
        if self.executor is None:
            return turn
        cancelled = threading.Event()
        self._cancellations[turn.id] = cancelled
        if background:
            worker = threading.Thread(
                target=self._execute,
                args=(turn.id, user_input, cancelled),
                daemon=True,
                name=f"hekgemi-turn-{turn.id[:8]}",
            )
            self._workers[turn.id] = worker
            worker.start()
        else:
            self._execute(turn.id, user_input, cancelled)
        return self.store.get_turn(turn.id)

    def _apply_turn_context(
        self, thread_id: str, values: dict[str, Any]
    ) -> tuple[Thread, dict[str, Any], str | None]:
        thread = self.store.get_thread(thread_id)
        if thread.archived:
            raise RuntimeError("Cannot change turn context on an archived thread")
        if thread.status != ThreadStatus.IDLE:
            raise RuntimeError("Cannot change turn context during an active turn")
        changes: dict[str, Any] = {}
        if cwd := values.get("cwd"):
            path = Path(cwd).expanduser()
            path = (Path(thread.cwd) / path).resolve() if not path.is_absolute() else path.resolve()
            if not path.is_dir():
                raise ValueError(f"Working directory does not exist: {path}")
            changes["cwd"] = str(path)
        if model := values.get("model"):
            changes["model"] = model
        permissions = values.get("permissions")
        sandbox = values.get("sandboxPolicy")
        if permissions is not None and sandbox is not None:
            raise ValueError("permissions cannot be combined with sandboxPolicy")
        if permissions is not None:
            if permissions not in {"read-only", "workspace-write", "danger-full-access"}:
                raise ValueError("Unknown permissions profile")
            changes["permission_profile"] = permissions
        if sandbox is not None:
            sandbox_type = sandbox["type"]
            if sandbox_type == "externalSandbox":
                raise ValueError("externalSandbox is not supported by the local runtime")
            profile = {
                "readOnly": "read-only",
                "workspaceWrite": "workspace-write",
                "dangerFullAccess": "danger-full-access",
            }[sandbox_type]
            roots = sandbox.get("writableRoots", [])
            if roots and {str(Path(root).resolve()) for root in roots} - {thread.cwd}:
                raise ValueError("Additional sandbox writableRoots are not supported")
            changes["permission_profile"] = profile
            network = sandbox.get("networkAccess", False)
            changes["network_access"] = network == "enabled" if isinstance(network, str) else network
        if changes.get("permission_profile") == "danger-full-access" and thread.permission_profile != "danger-full-access":
            raise ValueError("danger-full-access requires thread/permissions/set confirmation")
        if policy := values.get("approvalPolicy"):
            changes["approval_policy"] = {
                "untrusted": "always",
                "on-request": "on-request",
                "never": "never",
            }[policy]
        if effort := values.get("effort"):
            changes["reasoning_effort"] = effort
        if summary := values.get("summary"):
            changes["reasoning_summary"] = summary
        if "serviceTier" in values:
            changes["service_tier"] = values["serviceTier"]
        if personality := values.get("personality"):
            changes["personality"] = "" if personality == "none" else personality
        if collaboration := values.get("collaborationMode"):
            settings = collaboration["settings"]
            changes["collaboration_mode"] = collaboration["mode"]
            changes["model"] = settings["model"]
            changes["reasoning_effort"] = settings.get("reasoning_effort") or ""
            changes["developer_instructions"] = settings.get("developer_instructions") or ""
        target_cwd = changes.get("cwd", thread.cwd)
        if roots := values.get("runtimeWorkspaceRoots"):
            if {str(Path(root).resolve()) for root in roots} - {target_cwd}:
                raise ValueError("Additional runtimeWorkspaceRoots are not supported")
        if reviewer := values.get("approvalsReviewer"):
            if reviewer != "user":
                raise ValueError("Only the user approvalsReviewer is supported")
        if "additionalContext" in values:
            changes["additional_context"] = _additional_context(values["additionalContext"])
        client_user_message_id = _client_user_message_id(values.get("clientUserMessageId"))
        turn_options: dict[str, Any] = {}
        if (metadata := values.get("responsesapiClientMetadata")) is not None:
            turn_options["responsesapiClientMetadata"] = _responses_metadata(metadata)
        if (output_schema := values.get("outputSchema")) is not None:
            if not isinstance(output_schema, dict):
                raise ValueError("outputSchema must be a JSON object")
            turn_options["outputSchema"] = output_schema
        if client_user_message_id is not None:
            turn_options["clientUserMessageId"] = client_user_message_id
        unsupported = {"environments", "multiAgentMode"}
        if fields := sorted(name for name in unsupported if values.get(name) is not None):
            raise ValueError(f"Unsupported turn context: {', '.join(fields)}")
        changes = {name: value for name, value in changes.items() if getattr(thread, name) != value}
        if not changes:
            return thread, turn_options, client_user_message_id
        if close := getattr(self.executor, "close", None):
            close(thread_id)
        thread = self.store.update_thread(thread_id, **changes)
        self.store.append_event(
            "thread/context/updated",
            thread_id,
            {"context": self.store.turn_context(thread_id), "changes": sorted(changes)},
        )
        if "model" in changes:
            self.store.append_event("thread/model/updated", thread_id, {"model": thread.model})
        if "permission_profile" in changes:
            self.store.append_event(
                "thread/permissions/updated",
                thread_id,
                {"permissionProfile": thread.permission_profile},
            )
        return thread, turn_options, client_user_message_id

    def _execute(self, turn_id: str, user_input: UserInput, cancelled: threading.Event) -> None:
        turn = self.store.get_turn(turn_id)
        thread = self.store.get_thread(turn.thread_id)

        def emit(event_type: str, data: dict[str, Any]) -> Event:
            if event_type.startswith(("thread/", "turn/")):
                raise ValueError(f"Turn executors cannot emit Core-owned event: {event_type}")
            return self.store.append_event(event_type, thread.id, data, turn_id=turn.id)

        try:
            assert self.executor is not None
            with span("hekgemi.turn", thread_id=thread.id, turn_id=turn.id):
                outcome = self.executor(thread, turn, user_input, emit, cancelled)
            if cancelled.is_set() and self.store.get_turn(turn.id).status == TurnStatus.RUNNING:
                self.store.finish_turn(turn.id, TurnStatus.INTERRUPTED, error="Cancelled by user")
            elif self.store.get_turn(turn.id).status == TurnStatus.RUNNING:
                self.store.finish_turn(
                    turn.id,
                    outcome.status,
                    final_output=outcome.output,
                    usage=outcome.usage,
                    error=outcome.error,
                    create_final_item=not outcome.final_item_emitted,
                )
        except Exception as error:
            if self.store.get_turn(turn.id).status == TurnStatus.RUNNING:
                self.store.finish_turn(
                    turn.id,
                    TurnStatus.FAILED,
                    error=str(error) or type(error).__name__,
                )
        finally:
            self._workers.pop(turn.id, None)
            self._cancellations.pop(turn.id, None)

    def steer_turn(
        self,
        thread_id: str,
        content: UserInputValue,
        *,
        expected_turn_id: str,
        client_user_message_id: str | None = None,
        responses_metadata: dict[str, str] | None = None,
        additional_context: dict[str, dict[str, str]] | None = None,
    ) -> str:
        if not expected_turn_id:
            raise ValueError("expectedTurnId must not be empty")
        turn = self.store.active_turn(thread_id)
        if turn is None:
            raise ValueError("no active turn to steer")
        if turn.id != expected_turn_id:
            raise ValueError(f"expected active turn id `{expected_turn_id}` but found `{turn.id}`")
        if turn.kind == TurnKind.REVIEW:
            raise ValueError("cannot steer a review turn")
        if turn.kind == TurnKind.COMPACT:
            raise ValueError("cannot steer a compact turn")
        content = normalize_user_input(content)
        client_user_message_id = _client_user_message_id(client_user_message_id)
        responses_metadata = _responses_metadata(responses_metadata)
        additional_context = _additional_context(additional_context)
        thread = self.store.get_thread(thread_id)
        if thread.additional_context != additional_context:
            self.store.update_thread(thread_id, additional_context=additional_context)
            self.store.append_event(
                "thread/context/updated",
                thread_id,
                {"context": self.store.turn_context(thread_id), "changes": ["additional_context"]},
            )
        self.store.append_event(
            "item/created",
            thread_id,
            {
                "item": {
                    "id": new_id(),
                    "type": "user_message",
                    "content": content,
                    "steer": True,
                    **(
                        {"clientId": client_user_message_id}
                        if client_user_message_id is not None
                        else {}
                    ),
                }
            },
            turn_id=turn.id,
        )
        if steer := getattr(self.executor, "steer", None):
            if responses_metadata or additional_context:
                steer(
                    thread_id,
                    content,
                    responses_metadata=responses_metadata,
                    additional_context=additional_context,
                )
            else:
                steer(thread_id, content)
        return turn.id

    def interrupt_turn(self, thread_id: str, turn_id: str) -> Turn:
        turn = self.store.active_turn(thread_id)
        if turn is None:
            raise RuntimeError("Thread has no active turn")
        if turn.id != turn_id:
            raise RuntimeError(f"Active turn does not match turnId: expected {turn_id}, found {turn.id}")
        if cancellation := self._cancellations.get(turn.id):
            cancellation.set()
        if self.approvals:
            self.approvals.cancel_thread(thread_id)
        for child in self.store.list_threads(archived=None):
            if child.parent_thread_id == thread_id and (child_turn := self.store.active_turn(child.id)):
                self.interrupt_turn(child.id, child_turn.id)
        return self.store.finish_turn(turn.id, TurnStatus.INTERRUPTED, error="Cancelled by user")

    def wait_turn(self, turn_id: str, timeout: float | None = None) -> Turn:
        if worker := self._workers.get(turn_id):
            worker.join(timeout)
        return self.store.get_turn(turn_id)

    def set_name(self, thread_id: str, name: str) -> Thread:
        thread = self.store.update_thread(thread_id, name=name)
        self.store.append_event("thread/name/updated", thread_id, {"name": name})
        return thread

    def set_goal(self, thread_id: str, goal: str) -> Thread:
        thread = self.store.update_thread(thread_id, goal=goal)
        self.store.append_event("thread/goal/updated" if goal else "thread/goal/cleared", thread_id, {"goal": goal})
        return thread

    def set_permissions(self, thread_id: str, profile: str, *, confirmed: bool = False) -> Thread:
        if profile not in {"read-only", "workspace-write", "danger-full-access"}:
            raise ValueError("Unknown permission profile")
        thread = self.store.get_thread(thread_id)
        if thread.status == ThreadStatus.RUNNING:
            raise RuntimeError("Cannot change permissions during an active turn")
        if profile == "danger-full-access" and not confirmed:
            raise ValueError("danger-full-access requires explicit confirmation")
        if close := getattr(self.executor, "close", None):
            close(thread_id)
        approval_policy = "never" if profile == "danger-full-access" else "on-request"
        thread = self.store.update_thread(
            thread_id, permission_profile=profile, approval_policy=approval_policy
        )
        self.store.append_event(
            "thread/permissions/updated",
            thread_id,
            {"permissionProfile": profile, "approvalPolicy": approval_policy},
        )
        return thread

    def set_model(self, thread_id: str, model: str) -> Thread:
        thread = self.store.get_thread(thread_id)
        if thread.status == ThreadStatus.RUNNING:
            raise RuntimeError("Cannot change model during an active turn")
        if close := getattr(self.executor, "close", None):
            close(thread_id)
        thread = self.store.update_thread(thread_id, model=model)
        self.store.append_event("thread/model/updated", thread_id, {"model": model})
        return thread

    def set_collaboration_mode(self, thread_id: str, mode: str) -> Thread:
        if mode not in {"plan", "default"}:
            raise ValueError("Unknown collaboration mode")
        thread = self.store.get_thread(thread_id)
        if thread.status == ThreadStatus.RUNNING:
            raise RuntimeError("Cannot change collaboration mode during an active turn")
        if close := getattr(self.executor, "close", None):
            close(thread_id)
        thread = self.store.update_thread(thread_id, collaboration_mode=mode)
        self.store.append_event(
            "thread/context/updated",
            thread_id,
            {"context": self.store.turn_context(thread_id), "changes": ["collaboration_mode"]},
        )
        return thread

    def archive(self, thread_id: str) -> Thread:
        thread = self.store.get_thread(thread_id)
        if thread.status == ThreadStatus.RUNNING:
            raise RuntimeError("Cannot archive a running thread")
        self.store.append_event("thread/archived", thread_id, {})
        return self.store.update_thread(thread_id, archived=True)

    def unarchive(self, thread_id: str) -> Thread:
        thread = self.store.update_thread(thread_id, archived=False)
        self.store.append_event("thread/unarchived", thread_id, {})
        return thread

    def compact(self, thread_id: str, *, background: bool = True) -> Turn:
        thread = self.store.get_thread(thread_id)
        if thread.status != ThreadStatus.IDLE:
            raise RuntimeError("Cannot compact a running thread")
        turn = self.store.start_turn(thread_id, None, kind=TurnKind.COMPACT)
        item_id = new_id()
        self.store.append_event(
            "item/started",
            thread_id,
            {"item": {"id": item_id, "type": "compaction", "status": "in_progress"}},
            turn_id=turn.id,
        )
        cancelled = threading.Event()
        self._cancellations[turn.id] = cancelled
        if background:
            worker = threading.Thread(
                target=self._execute_compaction,
                args=(turn.id, item_id, cancelled, False),
                daemon=True,
                name=f"hekgemi-compact-{turn.id[:8]}",
            )
            self._workers[turn.id] = worker
            worker.start()
        else:
            self._execute_compaction(turn.id, item_id, cancelled, True)
        return self.store.get_turn(turn.id)

    def _execute_compaction(
        self, turn_id: str, item_id: str, cancelled: threading.Event, raise_errors: bool
    ) -> None:
        turn = self.store.get_turn(turn_id)
        thread = self.store.get_thread(turn.thread_id)

        def emit(event_type: str, data: dict[str, Any]) -> Event:
            if event_type.startswith(("thread/", "turn/")):
                raise ValueError(f"Compactors cannot emit Core-owned event: {event_type}")
            return self.store.append_event(event_type, thread.id, data, turn_id=turn.id)

        try:
            compact = getattr(self.executor, "compact", None)
            if compact is None:
                raise RuntimeError("Compaction requires a model executor")
            summary, state, usage = compact(thread, emit, cancelled)
            if cancelled.is_set() or self.store.get_turn(turn.id).status != TurnStatus.RUNNING:
                self.store.append_event(
                    "item/completed",
                    thread.id,
                    {"item": {"id": item_id, "type": "compaction", "status": "interrupted"}},
                    turn_id=turn.id,
                )
                return
            if state is not None:
                self.store.append_event("agent/checkpoint", thread.id, {"state": state}, turn_id=turn.id)
            self.store.append_event(
                "item/completed",
                thread.id,
                {"item": {"id": item_id, "type": "compaction", "status": "completed", "content": summary}},
                turn_id=turn.id,
            )
            self.store.finish_turn(
                turn.id, TurnStatus.COMPLETED, usage=usage, create_final_item=False
            )
        except Exception as error:
            if self.store.get_turn(turn.id).status == TurnStatus.RUNNING:
                self.store.append_event(
                    "item/completed",
                    thread.id,
                    {
                        "item": {
                            "id": item_id,
                            "type": "compaction",
                            "status": "failed",
                            "metadata": {"error": str(error) or type(error).__name__},
                        }
                    },
                    turn_id=turn.id,
                )
                self.store.finish_turn(
                    turn.id, TurnStatus.FAILED, error=str(error) or type(error).__name__
                )
            if raise_errors:
                raise
        finally:
            self._workers.pop(turn.id, None)
            self._cancellations.pop(turn.id, None)

    def fork(
        self,
        thread_id: str,
        *,
        last_turn_id: str | None = None,
        before_turn_id: str | None = None,
    ) -> Thread:
        return self.store.fork_thread(
            thread_id,
            last_turn_id=last_turn_id,
            before_turn_id=before_turn_id,
        )

    def delete(self, thread_id: str) -> None:
        thread = self.store.get_thread(thread_id)
        if thread.status == ThreadStatus.RUNNING:
            raise RuntimeError("Cannot delete a running thread")
        if close := getattr(self.executor, "close", None):
            close(thread_id)
        self.store.delete_thread(thread_id)

    def spawn_agent(
        self,
        parent_thread_id: str,
        task: str,
        *,
        role: str = "explorer",
        worktree: bool | None = None,
    ) -> Thread:
        parent = self.store.get_thread(parent_thread_id)
        if parent.parent_thread_id:
            raise RuntimeError("Subagents cannot spawn nested subagents")
        children = [thread for thread in self.store.list_threads(archived=None) if thread.parent_thread_id == parent.id]
        if len(children) >= 6:
            raise RuntimeError("A thread can have at most 6 subagents")
        if role not in {"explorer", "worker", "reviewer"}:
            raise ValueError("Unknown subagent role")
        use_worktree = role == "worker" if worktree is None else worktree
        cwd = Path(parent.cwd)
        git_info: dict[str, Any] = {"role": role}
        if use_worktree:
            worktrees_root = (self.store.root / "worktrees").resolve()
            worktrees_root.mkdir(parents=True, exist_ok=True)
            branch = f"codex/agent-{new_id()[:8]}"
            cwd = worktrees_root / branch.removeprefix("codex/")
            subprocess.run(
                ["git", "-C", parent.cwd, "worktree", "add", "-b", branch, str(cwd)],
                check=True,
                capture_output=True,
                text=True,
            )
            git_info |= {"worktree": True, "branch": branch, "sourceCwd": parent.cwd}
        child = self.store.create_thread(
            cwd,
            name=f"{role}: {task[:60]}",
            model=parent.model,
            permission_profile="read-only" if role in {"explorer", "reviewer"} else parent.permission_profile,
            approval_policy=parent.approval_policy,
            network_access=parent.network_access,
            reasoning_effort=parent.reasoning_effort,
            reasoning_summary=parent.reasoning_summary,
            service_tier=parent.service_tier,
            personality=parent.personality,
            collaboration_mode=parent.collaboration_mode,
            developer_instructions=parent.developer_instructions,
            additional_context=parent.additional_context,
            git_info=git_info,
            parent_thread_id=parent.id,
        )
        self.store.append_event(
            "agent/spawned", parent.id, {"childThreadId": child.id, "role": role, "worktree": str(cwd)}
        )
        self.start_turn(
            child.id,
            task,
            background=True,
            kind=TurnKind.REVIEW if role == "reviewer" else TurnKind.REGULAR,
        )
        return child

    def agent_status(self, parent_thread_id: str) -> list[dict[str, Any]]:
        return [
            thread.to_dict()
            for thread in self.store.list_threads(archived=None)
            if thread.parent_thread_id == parent_thread_id
        ]

    def wait_agent(self, child_thread_id: str, timeout: float | None = None) -> dict[str, Any]:
        thread = self.store.get_thread(child_thread_id)
        turns = self.store.turns(child_thread_id)
        if turns and turns[-1].status == TurnStatus.RUNNING:
            self.wait_turn(turns[-1].id, timeout)
        turn = self.store.turns(child_thread_id)[-1]
        return {
            "threadId": thread.id,
            "status": turn.status.value,
            "summary": turn.final_output or turn.error,
            "worktree": thread.cwd if thread.git_info.get("worktree") else "",
        }

    def interrupt_agent(self, child_thread_id: str) -> Thread:
        thread = self.store.get_thread(child_thread_id)
        if turn := self.store.active_turn(child_thread_id):
            self.interrupt_turn(child_thread_id, turn.id)
        return thread

    def close_agent(self, child_thread_id: str) -> Thread:
        self.interrupt_agent(child_thread_id)
        return self.archive(child_thread_id)

    def start_review(
        self,
        thread_id: str,
        target: dict[str, Any] | None = None,
        delivery: str = "inline",
    ) -> tuple[Turn, str]:
        target = {"type": "uncommittedChanges"} if target is None else target
        if not isinstance(target, dict):
            raise ValueError("Invalid review target")
        target_type = target.get("type")
        if target_type == "uncommittedChanges":
            scope, display = "Review all uncommitted changes relative to HEAD", "Review uncommitted changes"
        elif target_type == "baseBranch" and target.get("branch"):
            scope = f"Review changes relative to base branch {target['branch']}"
            display = scope
        elif target_type == "commit" and target.get("sha"):
            scope = f"Review commit {target['sha']}"
            display = f"Review commit {target.get('title') or target['sha']}"
        elif target_type == "custom" and target.get("instructions"):
            scope = str(target["instructions"])
            display = scope
        else:
            raise ValueError("Invalid review target")
        prompt = (
            f"{scope}. Do not modify files. Focus only on actionable correctness issues. "
            "Return a JSON array of findings with "
            "title, body, file, start, optional end, and priority 0-3; return [] when no issue is found."
        )
        if delivery == "inline":
            turn = self.start_turn(
                thread_id,
                prompt,
                kind=TurnKind.REVIEW,
                display_input=display,
            )
            return turn, thread_id
        if delivery == "detached":
            review = self.spawn_agent(thread_id, prompt, role="reviewer", worktree=False)
            return self.store.turns(review.id)[-1], review.id
        raise ValueError("Unknown review delivery")

    def git_action(self, thread_id: str, action: str, paths: list[str], *, confirmed: bool = False) -> dict[str, Any]:
        thread = self.store.get_thread(thread_id)
        commands = {
            "stage": ["git", "add", "--", *paths],
            "unstage": ["git", "restore", "--staged", "--", *paths],
            "revert": ["git", "restore", "--", *paths],
            "commit": ["git", "commit", "-m", paths[0] if paths else "HekGemi changes"],
            "push": ["git", "push"],
        }
        if action not in commands:
            raise ValueError("Unknown Git action")
        if action in {"commit", "push", "revert"} and not confirmed:
            raise ValueError(f"{action} requires explicit confirmation")
        result = subprocess.run(
            commands[action],
            cwd=thread.cwd,
            text=True,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
        )
        self.store.append_event(
            "git/action", thread_id, {"action": action, "paths": paths, "returncode": result.returncode}
        )
        return {"output": result.stdout + result.stderr, "returncode": result.returncode}
