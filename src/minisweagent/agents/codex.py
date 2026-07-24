"""Responses-first agent with structured tools, policy and resumable sessions."""

import json
import threading
import time
from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel

from minisweagent.agents.default import AgentConfig, DefaultAgent
from minisweagent.codex_context import load_agents_instructions
from minisweagent.codex_extensions import HookManager, load_skills
from minisweagent.codex_input import (
    UserInput,
    UserInputValue,
    normalize_user_input,
    user_input_model_content,
    user_input_text,
)
from minisweagent.codex_policy import ApprovalHandler, PermissionPolicy
from minisweagent.codex_tools import Tool, ToolContext, ToolRegistry, builtin_tools
from minisweagent.codex_types import ToolCall, ToolRisk
from minisweagent.exceptions import FormatError, InterruptAgentFlow, LimitsExceeded, TimeExceeded
from minisweagent.git_tools import git_tools
from minisweagent.models.utils.content_string import get_content_string
from minisweagent.session import SessionStore
from minisweagent.telemetry import span

TOOL_PROTOCOL_INSTRUCTIONS = """Interaction protocol:
- Use tools to inspect or change the workspace, and do not repeat a successful inspection unless new evidence requires it.
- When the task is fully handled, return a concise assistant message as the final response.
- If the task cannot continue, return an assistant message with the exact blocker and what is needed next.
Tool results and repository instructions are authoritative; preserve relevant reasoning and tool-call/output pairs."""


class CodexAgentConfig(AgentConfig):
    workspace_root: Path | None = None
    approval_policy: Literal["on-request", "never", "always"] = "on-request"
    permission_rules: dict[ToolRisk, Literal["allow", "ask", "deny"]] = {}
    plan_mode: bool = False
    session_path: Path | None = None
    resume: bool = False
    streaming: bool = False
    auto_compact_token_limit: int = 0
    compact_keep_tokens: int = 20_000
    thread_step_limit: int = 0
    thread_cost_limit: float = 0.0
    thread_wall_time_limit_seconds: int = 0
    skill_roots: list[Path] = []
    global_instructions_root: Path | None = None


@dataclass(frozen=True)
class TurnResult:
    status: Literal["completed", "cancelled", "failed", "limited"]
    submission: str = ""
    error: str = ""
    cost: float = 0.0
    n_calls: int = 0
    usage: dict = field(default_factory=dict)


class CodexAgent(DefaultAgent):
    def __init__(
        self,
        *args,
        tools: list[Tool] | None = None,
        approval_handler: ApprovalHandler | None = None,
        hooks: HookManager | None = None,
        event_sink: Callable[[str, dict], None] | None = None,
        config_class: type[BaseModel] = CodexAgentConfig,
        **kwargs,
    ):
        super().__init__(*args, config_class=config_class, **kwargs)
        cwd = Path(getattr(self.env.config, "cwd", "") or Path.cwd())
        default_root = cwd if self.env.__class__.__module__.endswith(".local") else Path.cwd()
        self.workspace_root = (self.config.workspace_root or default_root).resolve()
        self.context = ToolContext(self.env, self.workspace_root)
        self.permission_policy = PermissionPolicy(
            self.config.approval_policy, self.config.plan_mode, self.config.permission_rules
        )
        self.approval_handler = approval_handler
        self.hooks = hooks or HookManager()
        self.event_sink = event_sink
        selected_tools = tools or [*builtin_tools(), *git_tools()]
        self.skills = {skill.name: skill for skill in load_skills(*self.config.skill_roots)}
        if self.skills:
            from minisweagent.codex_tools import FunctionTool, object_schema

            selected_tools.append(
                FunctionTool(
                    "read_skill",
                    "Load the full instructions for an available skill when its metadata matches the task.",
                    object_schema({"name": {"type": "string", "enum": sorted(self.skills)}}, ["name"]),
                    "read",
                    lambda arguments, context: self.skills[arguments["name"]].instructions,
                )
            )
        self.registry = ToolRegistry(selected_tools, before_tool=self._before_tool, after_tool=self.hooks.after)
        self.session = SessionStore(self.config.session_path) if self.config.session_path else None
        self._cancelled = threading.Event()
        self._session_started = False
        self._turn_n_calls = 0
        self._turn_started_at = time.time()
        self._turn_start_cost = 0.0
        self._turn_usage: dict = {}
        self._steering: list[
            tuple[UserInput, dict[str, Any], dict[str, dict[str, str]]]
        ] = []
        self._steering_lock = threading.Lock()
        self._turn_approvals: set[tuple[str, ToolRisk]] = set()
        self._thread_approvals: set[tuple[str, ToolRisk]] = set()
        self._stream_items: dict[int, str] = {}
        self._stream_item_types: dict[str, str] = {}
        self._stream_completed: set[str] = set()
        self._stream_attempt_id = ""
        self._additional_context: dict[str, dict[str, str]] = {}
        self._turn_model_kwargs: dict[str, Any] = {}
        self._agents_instructions = load_agents_instructions(
            self.workspace_root, global_root=self.config.global_instructions_root
        )

    def emit(self, event_type: str, data: dict) -> None:
        if self.event_sink:
            self.event_sink(event_type, data)

    @staticmethod
    def _event_value(event, name: str, default=None):
        return event.get(name, default) if isinstance(event, dict) else getattr(event, name, default)

    @staticmethod
    def _serialize(value) -> dict:
        if isinstance(value, dict):
            return dict(value)
        return value.model_dump(mode="json") if hasattr(value, "model_dump") else {}

    def _canonical_output_item(self, value, index: int = 0) -> dict:
        item = self._serialize(value)
        item_type = item.get("type", "item")
        item_id = str(item.get("id") or self._stream_items.get(index) or uuid4().hex)
        self._stream_items[index] = item_id
        self._stream_item_types[item_id] = {
            "message": "assistant_message",
            "function_call": "tool",
        }.get(item_type, item_type)
        metadata = {"attemptId": self._stream_attempt_id, "modelCall": self._turn_n_calls}
        if item_type == "message":
            content = "".join(
                str(part.get("text", ""))
                for part in item.get("content", [])
                if isinstance(part, dict) and part.get("type") in {"output_text", "text"}
            )
            return {
                "id": item_id,
                "type": "assistant_message",
                "status": "completed",
                "content": content,
                "metadata": metadata,
            }
        if item_type == "reasoning":
            summary = "\n".join(
                str(part.get("text", "")) for part in item.get("summary", []) if isinstance(part, dict)
            )
            return {
                "id": item_id,
                "type": "reasoning",
                "status": "completed",
                "summary": summary,
                "metadata": metadata,
            }
        if item_type == "function_call":
            return {
                "id": item_id,
                "type": "tool",
                "status": "pending",
                "callId": item.get("call_id", ""),
                "name": item.get("name", ""),
                "arguments": item.get("arguments", ""),
                "metadata": metadata,
            }
        return {"id": item_id, "type": item_type, "status": item.get("status", "completed"), "metadata": item}

    def _tool_item_id(self, message: dict, call_id: str) -> str:
        for index, item in enumerate(message.get("output", [])):
            if item.get("call_id") == call_id:
                return self._stream_items.get(index) or str(item.get("id") or f"tool:{call_id}")
        return f"tool:{call_id}"

    @staticmethod
    def _redact(value):
        if isinstance(value, dict):
            return {
                key: "[REDACTED]"
                if key.lower() in {"api_key", "authorization", "password", "secret", "token"}
                or key.lower().endswith(("_api_key", "_secret", "_token"))
                else CodexAgent._redact(item)
                for key, item in value.items()
            }
        if isinstance(value, list):
            return [CodexAgent._redact(item) for item in value]
        return value

    def snapshot_state(self) -> dict:
        return {
            "messages": self._redact(deepcopy([message for message in self.messages if message.get("role") != "exit"])),
            "cost": self.cost,
            "n_calls": self.n_calls,
            "thread_approvals": [list(value) for value in sorted(self._thread_approvals)],
            "additional_context": deepcopy(self._additional_context),
        }

    def restore_state(self, state: dict) -> None:
        messages = state.get("messages")
        if not isinstance(messages, list) or not all(isinstance(message, dict) for message in messages):
            raise ValueError("Invalid agent checkpoint messages")
        self.messages = deepcopy([message for message in messages if message.get("role") != "exit"])
        self.cost = float(state.get("cost", 0.0))
        self.n_calls = int(state.get("n_calls", 0))
        self._thread_approvals = {
            (str(value[0]), value[1])
            for value in state.get("thread_approvals", [])
            if isinstance(value, list) and len(value) == 2
        }
        additional_context = state.get("additional_context", {})
        if not isinstance(additional_context, dict):
            raise ValueError("Invalid agent checkpoint additional context")
        self._additional_context = deepcopy(additional_context)
        if hasattr(self.model, "previous_response_id"):
            self.model.previous_response_id = ""
        if hasattr(self.model, "_state_fallback"):
            self.model._state_fallback = True
        self._session_started = True

    def checkpoint(self) -> None:
        self.emit("agent/checkpoint", {"state": self.snapshot_state()})

    def steer(
        self,
        content: UserInputValue,
        *,
        model_kwargs: dict[str, Any] | None = None,
        additional_context: dict[str, dict[str, str]] | None = None,
    ) -> None:
        with self._steering_lock:
            self._steering.append(
                (normalize_user_input(content), model_kwargs or {}, additional_context or {})
            )

    def _merge_additional_context(self, additional_context: dict[str, dict[str, str]]) -> None:
        for key, entry in sorted(additional_context.items()):
            if self._additional_context.get(key) == entry:
                continue
            tag = key if entry["kind"] == "application" else f"external_{key}"
            self.add_messages(
                self.model.format_message(
                    role="developer" if entry["kind"] == "application" else "user",
                    content=f"<{tag}>{entry['value']}</{tag}>",
                )
            )
        self._additional_context = deepcopy(additional_context)

    def _apply_steering(self) -> None:
        with self._steering_lock:
            steering, self._steering = self._steering, []
        for content, model_kwargs, additional_context in steering:
            self._merge_additional_context(additional_context)
            self._turn_model_kwargs = model_kwargs
            self.add_messages(self.model.format_message(role="user", content=self._model_input_content(content)))

    def _model_input_content(self, user_input: UserInputValue, *, text_override: str | None = None) -> list[dict]:
        user_input = normalize_user_input(user_input)
        content = user_input_model_content(user_input, text_override=text_override)
        for item in user_input:
            if item["type"] != "skill":
                continue
            skill = self.skills.get(item["name"])
            if skill is None or skill.path.resolve() != Path(item["path"]).resolve():
                raise ValueError(f"Unknown selected skill: {item['name']}")
            content.append({"type": "text", "text": f"Selected skill {skill.name}:\n\n{skill.instructions}"})
        return content

    @staticmethod
    def _add_usage(total: dict, usage: dict) -> None:
        for key, value in usage.items():
            if isinstance(value, dict):
                nested = total.setdefault(key, {})
                if isinstance(nested, dict):
                    CodexAgent._add_usage(nested, value)
            elif isinstance(value, (int, float)) and not isinstance(value, bool):
                total[key] = total.get(key, 0) + value

    @staticmethod
    def _tool_input_preview(call: ToolCall) -> str:
        if command := call.arguments.get("command"):
            return f"$ {str(command)[:500]}"
        if patch := call.arguments.get("patch"):
            files = [
                line.split(": ", 1)[1]
                for line in str(patch).splitlines()
                if line.startswith(("*** Add File: ", "*** Update File: ", "*** Delete File: ", "*** Move to: "))
            ]
            return ("patch " + ", ".join(files))[:500]
        return " ".join(f"{key}={str(value)[:200]}" for key, value in call.arguments.items())[:500]

    @staticmethod
    def _patch_changes(call: ToolCall) -> list[dict]:
        prefixes = {
            "*** Add File: ": "add",
            "*** Delete File: ": "delete",
            "*** Update File: ": "update",
        }
        changes = []
        for line in str(call.arguments.get("patch", "")).splitlines():
            if line.startswith("*** Move to: ") and changes[-1]["kind"]["type"] == "update":
                changes[-1]["kind"]["move_path"] = line.removeprefix("*** Move to: ")
            elif match := next(((prefix, kind) for prefix, kind in prefixes.items() if line.startswith(prefix)), None):
                prefix, kind = match
                change = {"path": line.removeprefix(prefix), "kind": {"type": kind}, "diff": ""}
                if kind == "update":
                    change["kind"]["move_path"] = None
                changes.append(change)
        return changes

    def _before_tool(self, call: ToolCall, tool: Tool) -> None:
        self._check_cancelled()
        self.hooks.before(call, tool)
        decision = self.permission_policy.decide(call, tool)
        risk = self.permission_policy.risk_for(call, tool)
        approval_key = (call.name, risk)
        if decision == "ask" and approval_key in self._turn_approvals | self._thread_approvals:
            decision = "allow"
        try:
            if decision == "deny":
                raise PermissionError(f"Tool '{tool.name}' is denied by policy")
            if decision == "ask":
                self.hooks.on_approval_requested(call, tool)
            with span("hekgemi.approval", tool=call.name, risk=risk, decision=decision):
                _, grant = (
                    self.permission_policy.authorize(call, tool, self.approval_handler)
                    if decision == "ask"
                    else (decision, None)
                )
            if grant and grant.scope == "turn":
                self._turn_approvals.add(approval_key)
            elif grant and grant.scope == "thread":
                self._thread_approvals.add(approval_key)
        except PermissionError:
            if self.session:
                self.session.append(
                    "approval",
                    {"call_id": call.call_id, "name": call.name, "risk": risk, "decision": "deny"},
                )
            raise
        if self.session:
            self.session.append(
                "approval",
                {"call_id": call.call_id, "name": call.name, "risk": risk, "decision": decision},
            )

    def set_mode(self, mode: Literal["plan", "work"]) -> None:
        self.permission_policy = PermissionPolicy(
            self.config.approval_policy, mode == "plan", self.config.permission_rules
        )
        self.config.plan_mode = mode == "plan"
        if self.session:
            self.session.append("mode", {"mode": mode})

    def handle_command(self, command: str) -> bool:
        if command not in {"/plan", "/work"}:
            return False
        self.set_mode("plan" if command == "/plan" else "work")
        return True

    def cancel(self) -> None:
        self._cancelled.set()
        if cancel := getattr(self.env, "cancel", None):
            cancel()
        if self.session:
            self.session.append("cancelled", {})

    def _check_cancelled(self) -> None:
        if self._cancelled.is_set():
            raise InterruptAgentFlow(
                {
                    "role": "exit",
                    "content": "Cancelled by user",
                    "extra": {"exit_status": "Cancelled", "submission": ""},
                }
            )

    def add_messages(self, *messages: dict) -> list[dict]:
        added = super().add_messages(*messages)
        if self.session:
            for message in added:
                self.session.append("message", {"message": message})
        return added

    def start_session(self, *, resume: bool | None = None, **kwargs) -> None:
        skill_metadata = "\n".join(
            f"- {skill.name}: {skill.description}" for skill in self.skills.values()
        )
        self.extra_template_vars |= {
            "agents_instructions": load_agents_instructions(
                self.workspace_root, global_root=self.config.global_instructions_root
            ),
            "skills_metadata": skill_metadata,
            **kwargs,
        }
        self._agents_instructions = self.extra_template_vars["agents_instructions"]
        checkpoint = self.session.resume() if self.session and (self.config.resume if resume is None else resume) else None
        if checkpoint:
            self.messages = [message for message in checkpoint["messages"] if message.get("role") != "exit"]
            self.cost = checkpoint.get("cost", 0.0)
            self.n_calls = checkpoint.get("n_calls", 0)
        else:
            self.messages = []
            system_message = self._render_template(self.config.system_template).rstrip()
            self.add_messages(
                self.model.format_message(
                    role="system", content=f"{system_message}\n\n{TOOL_PROTOCOL_INSTRUCTIONS}"
                ),
            )
        self._session_started = True

    def run_turn(
        self,
        user_input: UserInputValue,
        *,
        model_kwargs: dict[str, Any] | None = None,
        additional_context: dict[str, dict[str, str]] | None = None,
        **kwargs,
    ) -> TurnResult:
        user_input = normalize_user_input(user_input)
        prompt = user_input_text(user_input)
        if not self._session_started:
            self.start_session()
        current_instructions = load_agents_instructions(
            self.workspace_root, global_root=self.config.global_instructions_root
        )
        if current_instructions != self._agents_instructions:
            self._agents_instructions = current_instructions
            self.add_messages(
                self.model.format_message(
                    role="system", content=f"Repository instructions were refreshed:\n\n{current_instructions}"
                )
            )
        self._merge_additional_context(additional_context or {})
        self.hooks.on_turn_start(prompt)
        self.extra_template_vars |= {"task": prompt, **kwargs}
        self._turn_model_kwargs = model_kwargs or {}
        self._cancelled.clear()
        self._turn_n_calls = 0
        self._turn_started_at = time.time()
        self._turn_start_cost = self.cost
        self._turn_usage = {}
        self._turn_approvals.clear()
        self.n_consecutive_format_errors = 0
        has_user_turn = any(message.get("role") == "user" for message in self.messages)
        content = self._model_input_content(
            user_input,
            text_override=self._render_template(self.config.instance_template) if not has_user_turn else None,
        )
        self.add_messages(
            self.model.format_message(
                role="user",
                content=content,
            )
        )
        # Compact before the first model call when history is already over the limit.
        self._maybe_compact()
        result: TurnResult | None = None
        while True:
            try:
                message = self.query()
                if message.get("extra", {}).get("actions"):
                    self.execute_actions(message)
                elif submission := get_content_string(message).strip():
                    result = TurnResult(
                        "completed",
                        submission=submission,
                        cost=self.cost - self._turn_start_cost,
                        n_calls=self._turn_n_calls,
                        usage=self._turn_usage,
                    )
                else:
                    raise FormatError(
                        self.model.format_message(
                            role="user",
                            content="The response contained neither a tool call nor a final assistant message.",
                            extra={"interrupt_type": "FormatError"},
                        )
                    )
                self.n_consecutive_format_errors = 0
            except FormatError as error:
                self.n_consecutive_format_errors += 1
                if 0 < self.config.max_consecutive_format_errors <= self.n_consecutive_format_errors:
                    self.add_messages(*error.messages)
                    result = TurnResult(
                        "failed",
                        error="RepeatedFormatError",
                        cost=self.cost - self._turn_start_cost,
                        n_calls=self._turn_n_calls,
                        usage=self._turn_usage,
                    )
                else:
                    self.add_messages(*error.messages)
            except (LimitsExceeded, TimeExceeded) as error:
                result = TurnResult(
                    "limited",
                    error=error.messages[-1].get("content", type(error).__name__),
                    cost=self.cost - self._turn_start_cost,
                    n_calls=self._turn_n_calls,
                    usage=self._turn_usage,
                )
            except InterruptAgentFlow as error:
                result = TurnResult(
                    "cancelled",
                    error=error.messages[-1].get("content", "Cancelled by user"),
                    cost=self.cost - self._turn_start_cost,
                    n_calls=self._turn_n_calls,
                    usage=self._turn_usage,
                )
            except Exception as error:
                self.add_messages(
                    self.model.format_message(
                        role="assistant",
                        content=str(error) or type(error).__name__,
                        extra={"turn_status": "failed", "error_type": type(error).__name__},
                    )
                )
                result = TurnResult(
                    "failed",
                    error=str(error) or type(error).__name__,
                    cost=self.cost - self._turn_start_cost,
                    n_calls=self._turn_n_calls,
                    usage=self._turn_usage,
                )
            finally:
                self.save(self.config.output_path)
            if result is not None:
                break
        if self.session:
            self.session.append("turn_completed", result.__dict__)
            self.session.checkpoint(self.messages, cost=self.cost, n_calls=self.n_calls)
        self._turn_model_kwargs = {}
        self.checkpoint()
        self.hooks.on_turn_complete(result)
        return result

    def close_session(self) -> None:
        if self.session:
            self.session.checkpoint(self.messages, cost=self.cost, n_calls=self.n_calls)
            self.session.append("session_closed", {})
        self._session_started = False

    def run(self, task: str = "", **kwargs) -> dict:
        """Compatibility wrapper for the original one-task process lifecycle."""
        self.start_session(**kwargs)
        result = self.run_turn(task)
        exit_status = {
            "completed": "Completed",
            "cancelled": "Cancelled",
            "limited": "LimitsExceeded",
            "failed": "Failed",
        }[result.status]
        self.add_messages(
            {
                "role": "exit",
                "content": result.submission or result.error,
                "extra": {"exit_status": exit_status, "submission": result.submission},
            }
        )
        self.save(self.config.output_path)
        return self.messages[-1]["extra"]

    def _model_call_data(self, response: dict | None = None) -> dict:
        response = response or {}
        raw = response.get("raw_response", response)
        raw = raw if isinstance(raw, dict) else {}
        config = getattr(self.model, "config", None)
        return {
            "attemptId": self._stream_attempt_id,
            "call": self._turn_n_calls,
            "model": raw.get("model") or getattr(config, "model_name", ""),
            "provider": type(self.model).__name__,
            "responseId": response.get("response_id") or raw.get("id", ""),
            "status": response.get("status") or raw.get("status", ""),
            "usage": response.get("usage") or raw.get("usage") or {},
            "serviceTier": raw.get("service_tier"),
            "reasoning": raw.get("reasoning"),
            "text": raw.get("text"),
            "parallelToolCalls": raw.get("parallel_tool_calls"),
            "store": raw.get("store"),
        }

    @staticmethod
    def _failed_response_text(response) -> str:
        if not isinstance(response, dict):
            return str(response)
        parts = []
        for item in response.get("output", []):
            if not isinstance(item, dict):
                continue
            if item.get("type") == "message":
                text = "".join(
                    str(part.get("text", ""))
                    for part in item.get("content", [])
                    if isinstance(part, dict)
                ).strip()
                if text:
                    parts.append(f"assistant: {text}")
            elif item.get("type") == "reasoning":
                text = " ".join(
                    str(part.get("text", ""))
                    for part in item.get("summary", [])
                    if isinstance(part, dict)
                ).strip()
                if text:
                    parts.append(f"reasoning: {text}")
        return "\n".join(parts)

    def _reject_model_attempt(self, error: FormatError) -> None:
        message = error.messages[0] if error.messages else {}
        extra = message.get("extra", {})
        response = extra.get("response", {})
        text = self._failed_response_text(response).strip() or "(no displayable model output)"
        preview_size = 240
        reason = get_content_string(message).strip() or "Response did not satisfy the tool-call contract."
        for item_id in dict.fromkeys(self._stream_items.values()):
            self.emit(
                "item/completed",
                {
                    "item": {
                        "id": item_id,
                        "type": self._stream_item_types.get(item_id, "item"),
                        "status": "discarded",
                        "metadata": {"attemptId": self._stream_attempt_id, "rejected": True},
                    }
                },
            )
        data = self._model_call_data(response if isinstance(response, dict) else {}) | {
            "label": f"MODEL ATTEMPT #{self._turn_n_calls} REJECTED",
            "failureKind": "protocol",
            "reason": reason,
            "head": text[:preview_size],
            "tail": text[-preview_size:] if len(text) > preview_size else "",
        }
        self.emit("model/call_failed", self._redact(data))

    def query(self) -> dict:
        self._check_cancelled()
        self._apply_steering()
        turn_cost = self.cost - self._turn_start_cost
        if 0 < self.config.step_limit <= self._turn_n_calls or 0 < self.config.cost_limit <= turn_cost:
            raise LimitsExceeded(
                {
                    "role": "exit",
                    "content": "LimitsExceeded",
                    "extra": {"exit_status": "LimitsExceeded", "submission": ""},
                }
            )
        if (
            0 < self.config.thread_step_limit <= self.n_calls
            or 0 < self.config.thread_cost_limit <= self.cost
            or (
                0 < self.config.thread_wall_time_limit_seconds
                <= int(time.time() - self._start_time)
            )
        ):
            raise LimitsExceeded(
                {
                    "role": "exit",
                    "content": "ThreadLimitsExceeded",
                    "extra": {"exit_status": "ThreadLimitsExceeded", "submission": ""},
                }
            )
        if 0 < self.config.wall_time_limit_seconds <= int(time.time() - self._turn_started_at):
            raise TimeExceeded(
                {"role": "exit", "content": "TimeExceeded", "extra": {"exit_status": "TimeExceeded", "submission": ""}}
            )
        self.n_calls += 1
        self._turn_n_calls += 1
        self._stream_attempt_id = uuid4().hex
        self._stream_items = {}
        self._stream_item_types = {}
        self._stream_completed = set()
        tools = self.registry.schemas()
        query_kwargs = {"require_tool_call": False} | self._turn_model_kwargs
        if headers := query_kwargs.get("extra_headers"):
            configured = getattr(getattr(self.model, "config", None), "model_kwargs", {}).get(
                "extra_headers", {}
            )
            query_kwargs["extra_headers"] = configured | headers
        self.emit("model/call_started", self._model_call_data())
        try:
            with span("hekgemi.model", model=type(self.model).__name__, streaming=self.config.streaming):
                if self.config.streaming:
                    query_stream = getattr(self.model, "query_stream", None)
                    if query_stream is None:
                        raise ValueError("The configured model does not support Responses streaming")
                    message = query_stream(
                        self.messages,
                        tools=tools,
                        event_sink=self._record_stream_event,
                        **query_kwargs,
                    )
                else:
                    message = self.model.query(self.messages, tools=tools, **query_kwargs)
        except FormatError as error:
            extra = error.messages[0].get("extra", {}) if error.messages else {}
            self.cost += extra.get("cost", 0.0)
            self._add_usage(self._turn_usage, extra.get("usage", {}))
            self._reject_model_attempt(error)
            raise
        except Exception as error:
            self.emit(
                "model/call_failed",
                self._model_call_data()
                | {
                    "failureKind": "request",
                    "errorType": type(error).__name__,
                    "reason": str(error) or type(error).__name__,
                },
            )
            raise
        self.cost += message.get("extra", {}).get("cost", 0.0)
        model_response = message.get("extra", {}).get("model_response", {})
        self._add_usage(self._turn_usage, model_response.get("usage", {}))
        self.add_messages(message)
        if model_response:
            self.emit("item/model_response", {"response": self._redact(model_response)})
            for index, item in enumerate(model_response.get("output_items", [])):
                canonical = self._canonical_output_item(item, index)
                if canonical["id"] not in self._stream_completed:
                    self.emit("item/created", {"item": self._redact(canonical)})
        self.emit("model/call_completed", self._redact(self._model_call_data(model_response)))
        if self.session:
            self.session.append("model_response", message.get("extra", {}).get("model_response", {}))
        if model_response.get("status") == "incomplete":
            details = model_response.get("incomplete_details", {})
            raise LimitsExceeded(
                {
                    "role": "exit",
                    "content": f"Response incomplete: {details.get('reason', 'unknown')}",
                    "extra": {"exit_status": "ResponseIncomplete", "submission": ""},
                }
            )
        return message

    def _record_stream_event(self, event) -> None:
        event_type = str(self._event_value(event, "type", ""))
        index = int(self._event_value(event, "output_index", 0))
        if event_type == "response.output_item.added":
            item = self._canonical_output_item(self._event_value(event, "item", {}), index)
            item["status"] = "in_progress" if item["type"] != "tool" else "pending"
            self.emit("item/started", {"item": item})
        elif event_type == "response.output_text.delta":
            item_id = self._stream_items.setdefault(index, uuid4().hex)
            self._stream_item_types[item_id] = "assistant_message"
            self.emit("item/delta", {"itemId": item_id, "type": "assistant_message", "field": "content", "delta": self._event_value(event, "delta", "")})
        elif event_type == "response.reasoning_summary_text.delta":
            item_id = self._stream_items.setdefault(index, uuid4().hex)
            self._stream_item_types[item_id] = "reasoning"
            self.emit("item/delta", {"itemId": item_id, "type": "reasoning", "field": "summary", "delta": self._event_value(event, "delta", "")})
        elif event_type == "response.function_call_arguments.delta":
            item_id = self._stream_items.setdefault(index, uuid4().hex)
            self._stream_item_types[item_id] = "tool"
            self.emit("item/delta", {"itemId": item_id, "type": "tool", "field": "output", "delta": self._event_value(event, "delta", "")})
        elif event_type == "response.output_item.done":
            item = self._canonical_output_item(self._event_value(event, "item", {}), index)
            self.emit("item/completed", {"item": item})
            self._stream_completed.add(item["id"])
        elif event_type in {"response.failed", "error"}:
            error = self._serialize(self._event_value(event, "error", {}))
            self.emit(
                "item/created",
                {"item": {"id": uuid4().hex, "type": "error", "status": "completed", "content": str(error)}},
            )
        if self.session:
            data = event if isinstance(event, dict) else event.model_dump(mode="json")
            self.session.append("stream_event", {"event": data})

    def execute_actions(self, message: dict) -> list[dict]:
        outputs = []
        for action in message.get("extra", {}).get("actions", []):
            self._check_cancelled()
            call = ToolCall(action["tool_call_id"], action["tool_name"], action["arguments"])
            tool = self.registry.get(call.name)
            self.emit(
                "item/tool_started",
                {
                    "callId": call.call_id,
                    "itemId": next(
                        (
                            item_id
                            for index, item_id in self._stream_items.items()
                            if index < len(message.get("output", []))
                            and message["output"][index].get("call_id") == call.call_id
                        ),
                        f"tool:{call.call_id}",
                    ),
                    "name": call.name,
                    "argumentKeys": sorted(call.arguments),
                    "inputPreview": self._tool_input_preview(call),
                    "sideEffecting": bool(tool and tool.risk != "read"),
                }
                | ({"changes": self._patch_changes(call)} if call.name == "apply_patch" else {}),
            )
            with span("hekgemi.tool", tool=call.name, side_effecting=bool(tool and tool.risk != "read")):
                result = self.registry.execute(call, self.context)
            self.emit(
                "item/tool_completed",
                {
                    "callId": call.call_id,
                    "itemId": self._tool_item_id(message, call.call_id),
                    "name": call.name,
                    "status": "failed" if result.is_error else "completed",
                    "isError": result.is_error,
                    "output": result.output,
                },
            )
            outputs.append(
                {
                    "output": result.output,
                    "returncode": 1 if result.is_error else 0,
                    "exception_info": result.output if result.is_error else "",
                    "extra": result.metadata,
                }
            )
            if self.session:
                self.session.append("tool_result", {"call": action, "result": result.__dict__})
        added = self.add_messages(*self.model.format_observation_messages(message, outputs, self.get_template_vars()))
        if self.session:
            self.session.checkpoint(self.messages, cost=self.cost, n_calls=self.n_calls)
        self._maybe_compact()
        self.checkpoint()
        return added

    def _maybe_compact(self) -> None:
        before_tokens = self._estimate_tokens(self.messages)
        if not self.config.auto_compact_token_limit or before_tokens <= self.config.auto_compact_token_limit:
            return
        try:
            self.compact_with_model("auto", "context_limit")
        except Exception as error:
            # Never abort a turn because auto-compaction failed; fall back locally.
            compacted = [message for message in self.messages if message.get("role") != "system"]
            summary = self._local_compaction_summary(compacted)
            if not summary:
                return
            self.compact(
                summary,
                keep_tokens=self.config.compact_keep_tokens,
                metadata={
                    "trigger": "auto",
                    "reason": "context_limit",
                    "implementation": "local_fallback",
                    "error": str(error) or type(error).__name__,
                    "beforeTokens": before_tokens,
                },
            )

    def compact_with_model(
        self, trigger: str = "manual", reason: str = "user_requested", *, emit_item: bool = True
    ) -> tuple[str, dict]:
        if trigger == "manual":
            self._cancelled.clear()
        self._check_cancelled()
        before_tokens = self._estimate_tokens(self.messages)
        first_kept = self._first_kept_message(self.config.compact_keep_tokens)
        if trigger == "manual" and first_kept <= 0:
            first_kept = len(self.messages)
        compacted = [message for message in self.messages[:first_kept] if message.get("role") != "system"]
        if not compacted:
            raise ValueError("No conversation context to compact")
        prompt = self.model.format_message(
            role="user",
            content=(
                "Summarize the conversation state for another coding agent. Preserve the user goal, repository "
                "constraints, decisions, files changed, tool results, failures, and remaining work. Return only "
                "the durable summary.\n\n"
                + "\n\n".join(
                    f"{item.get('role') or item.get('type', 'event')}: {get_content_string(item)}"
                    for item in compacted
                )
            ),
        )
        attempt_id = uuid4().hex
        item_id = uuid4().hex
        metadata = {
            "trigger": trigger,
            "reason": reason,
            "implementation": "model_summary",
            "beforeTokens": before_tokens,
            "replacedMessages": len(compacted),
        }
        if emit_item:
            self.emit("item/started", {"item": {"id": item_id, "type": "compaction", "status": "in_progress", "metadata": metadata}})
        self.emit("model/call_started", {"attemptId": attempt_id, "kind": "compaction", "model": self._model_call_data()["model"]})
        previous_response_id = getattr(self.model, "previous_response_id", None)
        try:
            try:
                response = self.model.query([prompt], tools=[], require_tool_call=False, _force_stateless=True)
            except Exception as error:
                self.emit(
                    "model/call_failed",
                    {
                        "attemptId": attempt_id,
                        "kind": "compaction",
                        "failureKind": "request",
                        "errorType": type(error).__name__,
                        "reason": str(error) or type(error).__name__,
                    },
                )
                if emit_item:
                    self.emit(
                        "item/completed",
                        {
                            "item": {
                                "id": item_id,
                                "type": "compaction",
                                "status": "failed",
                                "metadata": metadata | {"error": str(error) or type(error).__name__},
                            }
                        },
                    )
                raise
        finally:
            if previous_response_id is not None:
                self.model.previous_response_id = previous_response_id
        self._check_cancelled()
        self.n_calls += 1
        self._turn_n_calls += 1
        self.cost += response.get("extra", {}).get("cost", 0.0)
        model_response = response.get("extra", {}).get("model_response", {})
        self._add_usage(self._turn_usage, model_response.get("usage", {}))
        summary = get_content_string(response).strip()
        if not summary:
            summary = self._local_compaction_summary(compacted)
            metadata["implementation"] = "local_fallback"
            metadata["error"] = "Compaction model returned an empty summary"
            if not summary:
                if emit_item:
                    self.emit(
                        "item/completed",
                        {
                            "item": {
                                "id": item_id,
                                "type": "compaction",
                                "status": "failed",
                                "metadata": metadata,
                            }
                        },
                    )
                raise ValueError("Compaction model returned an empty summary")
        usage = model_response.get("usage", {})
        self.emit("model/call_completed", {"attemptId": attempt_id, "kind": "compaction", "usage": usage})
        self.compact(
            summary,
            keep_tokens=self.config.compact_keep_tokens,
            metadata=metadata | {"itemId": item_id},
            force=trigger == "manual",
            emit_item=emit_item,
        )
        return summary, usage

    @staticmethod
    def _local_compaction_summary(messages: list[dict], *, limit: int = 12_000) -> str:
        """Build a non-empty durable summary when the compaction model returns nothing."""
        lines: list[str] = [
            "Local compaction fallback (model summary was empty). Preserve these facts for continuity:"
        ]
        for message in messages:
            role = message.get("role") or message.get("type") or "event"
            text = get_content_string(message).strip()
            if not text:
                continue
            snippet = text if len(text) <= 800 else f"{text[:800]}…"
            lines.append(f"- {role}: {snippet}")
        summary = "\n".join(lines)
        if len(lines) <= 1:
            return ""
        return summary if len(summary) <= limit else summary[: limit - 1] + "…"

    @staticmethod
    def _estimate_tokens(messages: list[dict]) -> int:
        return max(1, (len(json.dumps(messages, ensure_ascii=False).encode()) + 3) // 4)

    def _first_kept_message(self, keep_tokens: int) -> int:
        first_kept = len(self.messages)
        tokens = 0
        while first_kept and tokens < keep_tokens:
            first_kept -= 1
            tokens += self._estimate_tokens([self.messages[first_kept]])
        while first_kept > 0 and self.messages[first_kept].get("type") == "function_call_output":
            first_kept -= 1
        return first_kept

    def compact(
        self,
        summary: str,
        keep_tokens: int = 20_000,
        metadata: dict | None = None,
        *,
        force: bool = False,
        emit_item: bool = True,
    ) -> None:
        first_kept = self._first_kept_message(keep_tokens)
        if force and first_kept <= 0:
            first_kept = len(self.messages)
        if first_kept <= 0:
            return
        system = [message for message in self.messages if message.get("role") == "system"]
        kept = [message for message in self.messages[first_kept:] if message.get("role") != "system"]
        self.messages = system + [
            self.model.format_message(role="user", content=f"Previous context summary:\n{summary}")
        ] + kept
        data = {
            "keptMessages": len(kept),
            "afterTokens": self._estimate_tokens(self.messages),
            **(metadata or {"trigger": "manual", "reason": "user_requested", "implementation": "provided_summary"}),
        }
        item_id = data.pop("itemId", uuid4().hex)
        if emit_item:
            self.emit("item/completed", {"item": {"id": item_id, "type": "compaction", "status": "completed", "content": summary, "metadata": data}})
        if self.session:
            events = self.session.events()
            self.session.compact(summary, events[-1].seq if events else 0, **data)
            self.session.checkpoint(self.messages, cost=self.cost, n_calls=self.n_calls)

    def serialize(self, *extra_dicts) -> dict:
        data = super().serialize(*extra_dicts)
        data["trajectory_format"] = "mini-swe-agent-2.0"
        if self.session:
            data["session"] = {"path": str(self.session.path), "events": len(self.session.events())}
        return data
