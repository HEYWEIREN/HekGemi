"""Codex-inspired JSON-RPC app server for HekGemi clients."""

import asyncio
import json
import platform
import socket
import socketserver
import stat
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from minisweagent.automation import AutomationManager
from minisweagent.browser import BrowserHost
from minisweagent.codex_input import normalize_user_input
from minisweagent.commands import command_specs, resolve_command
from minisweagent.diagnostics import run_doctor
from minisweagent.extension_host import ExtensionHost
from minisweagent.hekgemi_config import load_config, write_config_values
from minisweagent.memory import MemoryStore
from minisweagent.runtime import ThreadManager, ThreadStore
from minisweagent.runtime.protocol_v2 import (
    PROTOCOL_VERSION,
    validate_client_notification_params,
    validate_rpc_params,
    validate_rpc_result,
    validate_server_notification_params,
    validate_server_request_params,
    validate_server_request_result,
)
from minisweagent.runtime.types import Event, new_id
from minisweagent.runtime.wire import event_to_notifications, item_to_codex, thread_to_codex, turn_to_codex
from minisweagent.telemetry import span
from minisweagent.terminal import TerminalManager
from minisweagent.workspace_fs import (
    filesystem_diff,
    import_files_into_workspace,
    import_local_paths,
    list_workspace,
    pick_directory,
    pick_files,
    read_workspace,
    repair_path_encoding,
    resolve_workspace_root,
    snapshot_workspace,
    write_workspace,
)


class RpcError(Exception):
    def __init__(self, code: int, message: str, data: Any = None):
        self.code = code
        self.message = message
        self.data = data
        super().__init__(message)


@dataclass
class AppServerConnection:
    server: "AppServer"
    enforce_handshake: bool = True
    configured: bool = False
    initialized: bool = False
    client_info: dict[str, Any] = field(default_factory=dict)
    capabilities: dict[str, Any] = field(default_factory=dict)
    sink: Callable[[dict[str, Any]], None] | None = None
    pending_server_requests: dict[str, dict[str, Any]] = field(default_factory=dict)

    def configure(self, params: dict[str, Any]) -> None:
        self.client_info = dict(params.get("clientInfo") or {})
        self.capabilities = dict(params.get("capabilities") or {})
        self.configured = True

    def handle(self, request: object) -> dict[str, Any] | None:
        return self.server.handle(request, connection=self)

    def subscribe(self, sink: Callable[[dict[str, Any]], None]) -> Callable[[], None]:
        def filtered(message: dict[str, Any]) -> None:
            if (not self.enforce_handshake or self.initialized) and message.get("method") not in set(
                self.capabilities.get("optOutNotificationMethods") or []
            ):
                sink(message)

        return self.server._subscribe(filtered, self)


class AppServer:
    protocol_version = PROTOCOL_VERSION

    def __init__(
        self,
        manager: ThreadManager,
        approval_resolver: Callable[[str, str, str, str, str], Any] | None = None,
    ):
        self.manager = manager
        self.approval_resolver = approval_resolver
        self.extensions = ExtensionHost(manager.store.root)
        self.terminals = TerminalManager()
        self.automations = AutomationManager(manager)
        self.browser = BrowserHost()
        self.memory = MemoryStore(manager.store.root)
        self._terminal_items: dict[str, dict[str, Any]] = {}
        self._workspace_baselines: dict[str, dict[str, Any]] = {}
        self._accepted_change_paths: dict[str, set[str]] = {}
        self._notification_sinks: list[Callable[[dict[str, Any]], None]] = []
        self._sink_lock = threading.Lock()
        self._default_connection = AppServerConnection(self, enforce_handshake=False)
        self._connections = [self._default_connection]
        self._thread_connections: dict[str, AppServerConnection] = {}
        self.manager.store.subscribe(self._notify)

    @property
    def initialized(self) -> bool:
        return self._default_connection.initialized

    def connect(self) -> AppServerConnection:
        connection = AppServerConnection(self)
        with self._sink_lock:
            self._connections.append(connection)
        return connection

    def subscribe(self, sink: Callable[[dict[str, Any]], None]) -> Callable[[], None]:
        return self._default_connection.subscribe(sink)

    def _subscribe(
        self, sink: Callable[[dict[str, Any]], None], connection: AppServerConnection
    ) -> Callable[[], None]:
        with self._sink_lock:
            self._notification_sinks.append(sink)
            connection.sink = sink

        def unsubscribe() -> None:
            with self._sink_lock:
                if sink in self._notification_sinks:
                    self._notification_sinks.remove(sink)
                connection.sink = None
                if connection is not self._default_connection and connection in self._connections:
                    self._connections.remove(connection)
            self._disconnect(connection)

        if connection.initialized:
            self._deliver_pending_approvals(connection)
        return unsubscribe

    def _notify(self, event: Event) -> None:
        if event.type == "turn/started":
            self._accepted_change_paths[event.thread_id] = set()
            self._capture_workspace_baseline(event.thread_id)
        if event.type == "approval/required":
            self._send_approval_request(event)
            return
        with self._sink_lock:
            sinks = list(self._notification_sinks)
        for notification in event_to_notifications(event, self.manager.store):
            validate_server_notification_params(notification["method"], notification["params"])
            for sink in sinks:
                try:
                    sink(notification)
                except (BrokenPipeError, ConnectionError, OSError):
                    with self._sink_lock:
                        if sink in self._notification_sinks:
                            self._notification_sinks.remove(sink)

    def _capture_workspace_baseline(self, thread_id: str) -> None:
        try:
            thread = self.manager.store.get_thread(thread_id)
            root = resolve_workspace_root(thread_cwd=thread.cwd, cwd=thread.cwd)
            self._workspace_baselines[thread_id] = snapshot_workspace(root)
        except (KeyError, OSError, ValueError):
            return

    def _workspace_diff(self, thread_id: str, *, max_bytes: int = 2_000_000) -> dict[str, Any]:
        thread = self.manager.store.get_thread(thread_id)
        cwd = Path(repair_path_encoding(thread.cwd)).expanduser()
        accepted = self._accepted_change_paths.setdefault(thread_id, set())
        status = subprocess.run(
            ["git", "status", "--short"], cwd=cwd, text=True, capture_output=True
        )
        if status.returncode == 0:
            diff = subprocess.run(
                ["git", "diff", "HEAD", "--no-ext-diff", "--no-color"],
                cwd=cwd,
                text=True,
                capture_output=True,
            ).stdout
            files = [
                {"status": line[:2].strip(), "path": line[3:]}
                for line in status.stdout.splitlines()
                if len(line) >= 4 and line[3:] not in accepted
            ]
            untracked = [item["path"] for item in files if item["status"] == "??"]
            untracked_patch, untracked_truncated = self._untracked_patch(
                cwd, untracked, max(0, max_bytes - len(diff))
            )
            patch = diff + untracked_patch
            return {
                "available": True,
                "patch": patch[:max_bytes],
                "files": files,
                "dirty": bool(files),
                "truncated": len(patch) > max_bytes or untracked_truncated,
                "source": "git",
            }

        baseline = self._workspace_baselines.get(thread_id)
        since = None
        turns = self.manager.store.turns(thread_id)
        if turns:
            since = float(turns[-1].started_at)
        try:
            root = resolve_workspace_root(thread_cwd=thread.cwd, cwd=thread.cwd)
        except (OSError, ValueError):
            return {
                "available": False,
                "patch": "",
                "files": [],
                "dirty": False,
                "truncated": False,
                "source": "filesystem",
            }

        if baseline is None:
            current = snapshot_workspace(root)
            if since is not None:
                seeded_files: dict[str, Any] = {}
                for path, meta in (current.get("files") or {}).items():
                    if float(meta.get("mtime") or 0) + 0.001 < since:
                        seeded_files[path] = meta
                    else:
                        seeded_files[path] = {"size": 0, "mtime": since, "content": ""}
                baseline = {"root": str(root), "capturedAt": since, "files": seeded_files}
            else:
                baseline = current
            self._workspace_baselines[thread_id] = baseline

        try:
            result = filesystem_diff(root, baseline, max_bytes=max_bytes, since_mtime=since)
            files = [item for item in list(result.get("files") or []) if item.get("path") not in accepted]
            return {
                "available": bool(result.get("available")),
                "patch": str(result.get("patch") or ""),
                "files": files,
                "dirty": bool(files),
                "truncated": bool(result.get("truncated")),
                "source": "filesystem",
            }
        except (OSError, ValueError):
            return {
                "available": False,
                "patch": "",
                "files": [],
                "dirty": False,
                "truncated": False,
                "source": "filesystem",
            }

    def _is_git_repo(self, thread_id: str) -> bool:
        thread = self.manager.store.get_thread(thread_id)
        cwd = Path(repair_path_encoding(thread.cwd)).expanduser()
        return (
            subprocess.run(
                ["git", "rev-parse", "--is-inside-work-tree"],
                cwd=cwd,
                text=True,
                capture_output=True,
            ).returncode
            == 0
        )

    def _decide_workspace_changes(
        self,
        thread_id: str,
        action: str,
        paths: list[str],
        *,
        confirmed: bool = False,
    ) -> dict[str, Any]:
        if action == "reject" and not confirmed:
            raise RpcError(-32602, "reject requires explicit confirmation")
        if not paths:
            raise RpcError(-32602, "paths required")

        accepted = self._accepted_change_paths.setdefault(thread_id, set())
        thread = self.manager.store.get_thread(thread_id)
        root = resolve_workspace_root(thread_cwd=thread.cwd, cwd=thread.cwd)
        is_git = self._is_git_repo(thread_id)
        notes: list[str] = []

        if action == "accept":
            if not is_git:
                baseline = self._workspace_baselines.setdefault(
                    thread_id, snapshot_workspace(root)
                )
                files = baseline.setdefault("files", {})
                for relative in paths:
                    target = root / relative
                    if target.is_file():
                        try:
                            raw = target.read_bytes()
                            stat = target.stat()
                        except OSError as error:
                            notes.append(f"{relative}: {error}")
                            continue
                        entry: dict[str, Any] = {
                            "size": int(stat.st_size),
                            "mtime": float(stat.st_mtime),
                        }
                        if b"\x00" not in raw[:4096] and len(raw) <= 200_000:
                            try:
                                entry["content"] = raw.decode("utf-8")
                            except UnicodeDecodeError:
                                pass
                        files[relative] = entry
                    else:
                        files.pop(relative, None)
                    accepted.add(relative)
                    notes.append(f"accepted {relative}")
            else:
                for relative in paths:
                    accepted.add(relative)
                    notes.append(f"accepted {relative}")
            return {"output": "\n".join(notes), "returncode": 0}

        # reject / restore
        if is_git:
            result = self.manager.git_action(thread_id, "revert", paths, confirmed=True)
            for relative in paths:
                target = root / relative
                status = subprocess.run(
                    ["git", "status", "--short", "--", relative],
                    cwd=root,
                    text=True,
                    capture_output=True,
                )
                if status.stdout.strip().startswith("??") and target.exists():
                    try:
                        target.unlink()
                        notes.append(f"removed untracked {relative}")
                    except OSError as error:
                        notes.append(f"{relative}: {error}")
                accepted.discard(relative)
            output = str(result.get("output") or "")
            if notes:
                output = (output + "\n" + "\n".join(notes)).strip()
            return {"output": output, "returncode": int(result.get("returncode") or 0)}

        baseline = self._workspace_baselines.setdefault(thread_id, snapshot_workspace(root))
        files = baseline.setdefault("files", {})
        for relative in paths:
            target = root / relative
            before = files.get(relative)
            try:
                if before is None:
                    if target.exists() and target.is_file():
                        target.unlink()
                        notes.append(f"removed {relative}")
                    accepted.discard(relative)
                    continue
                content = before.get("content")
                # Seeded placeholder (no preimage) — cannot safely restore.
                if content is None or (
                    content == "" and int(before.get("size") or 0) == 0 and target.exists()
                ):
                    if content == "" and int(before.get("size") or 0) == 0 and not target.exists():
                        files.pop(relative, None)
                        accepted.discard(relative)
                        notes.append(f"removed {relative}")
                        continue
                    notes.append(f"{relative}: 缺少变更前内容，无法回退")
                    continue
                write_workspace(root, relative, str(content))
                notes.append(f"restored {relative}")
                accepted.discard(relative)
            except (OSError, ValueError) as error:
                notes.append(f"{relative}: {error}")
        return {"output": "\n".join(notes), "returncode": 0}

    def _send_approval_request(
        self, event: Event, preferred_connection: AppServerConnection | None = None
    ) -> None:
        data = event.data
        approval_id = str(data["id"])
        request_id = f"approval:{approval_id}"
        with self._sink_lock:
            if any(request_id in connection.pending_server_requests for connection in self._connections):
                return
            connection = preferred_connection or self._thread_connections.get(event.thread_id)
            if not connection or not connection.sink:
                connection = next((item for item in self._connections if item.sink and item.initialized), None)
        if not connection or not connection.sink:
            return
        item_id = str(data.get("callId") or approval_id)
        for previous in reversed(self.manager.store.events(event.thread_id)):
            if previous.type == "item/tool_started" and previous.data.get("callId") == data.get("callId"):
                item_id = str(previous.data.get("itemId") or item_id)
                break
        common = {
            "threadId": event.thread_id,
            "turnId": str(event.turn_id or ""),
            "itemId": item_id,
            "startedAtMs": int(event.timestamp * 1000),
        }
        if data.get("tool") == "apply_patch":
            method = "item/fileChange/requestApproval"
            params = common | {"reason": None, "grantRoot": None}
        else:
            method = "item/commandExecution/requestApproval"
            params = common | {
                "approvalId": approval_id,
                "environmentId": None,
                "reason": None,
                "command": next(iter(data.get("commands", [])), str(data.get("tool", ""))),
                "cwd": self.manager.store.get_thread(event.thread_id).cwd,
                "commandActions": [],
                "availableDecisions": ["accept", "acceptForSession", "decline", "cancel"],
            }
        validate_server_request_params(method, params)
        connection.pending_server_requests[request_id] = {
            "approvalId": approval_id,
            "threadId": event.thread_id,
            "method": method,
        }
        try:
            connection.sink({"id": request_id, "method": method, "params": params})
        except (BrokenPipeError, ConnectionError, OSError):
            self._disconnect(connection)

    def _deliver_pending_approvals(self, connection: AppServerConnection) -> None:
        if not self.manager.approvals:
            return
        for pending in self.manager.approvals.pending():
            turn = self.manager.store.active_turn(pending["threadId"])
            self._send_approval_request(
                Event(
                    id=new_id(),
                    thread_id=pending["threadId"],
                    turn_id=turn.id if turn else None,
                    seq=0,
                    type="approval/required",
                    timestamp=time.time(),
                    data=pending,
                ),
                connection,
            )

    def _handle_server_response(
        self, connection: AppServerConnection, response: dict[str, Any]
    ) -> None:
        pending = connection.pending_server_requests.pop(str(response.get("id")), None)
        if not pending:
            return
        result = response.get("result")
        try:
            if "error" in response:
                raise ValueError
            validate_server_request_result(pending["method"], result)
            assert isinstance(result, dict)
            decision = str(result["decision"])
        except (AssertionError, KeyError, TypeError, ValueError):
            decision = "decline"
        approved = decision in {"accept", "acceptForSession"}
        scope = "thread" if decision == "acceptForSession" else "once"
        self._resolve_approval(
            pending["threadId"],
            pending["approvalId"],
            "approve" if approved else "reject",
            "",
            scope,
        )
        if decision == "cancel" and (turn := self.manager.store.active_turn(pending["threadId"])):
            self.manager.interrupt_turn(pending["threadId"], turn.id)

    def _resolve_approval(
        self, thread_id: str, request_id: str, decision: str, comment: str, scope: str
    ) -> Any:
        if self.approval_resolver:
            return self.approval_resolver(thread_id, request_id, decision, comment, scope)
        if self.manager.approvals:
            return self.manager.approvals.resolve(request_id, decision, scope, comment)
        raise RuntimeError("This server has no pending approval host")

    def _disconnect(self, connection: AppServerConnection) -> None:
        pending = list(connection.pending_server_requests.values())
        connection.pending_server_requests.clear()
        for request in pending:
            try:
                self._resolve_approval(
                    request["threadId"], request["approvalId"], "reject", "Approval client disconnected", "once"
                )
            except RuntimeError:
                pass

    def _sync_terminal_item(self, session_id: str) -> None:
        item = self._terminal_items.get(session_id)
        if not item or item["completed"]:
            return
        session = self.terminals.read(session_id, 0)
        if session["offset"] > item["offset"]:
            output = self.terminals.read(session_id, item["offset"])["output"]
            self.manager.store.append_event(
                "item/delta",
                item["threadId"],
                {"itemId": item["itemId"], "type": "user_shell", "field": "output", "delta": output},
            )
            item["offset"] = session["offset"]
        if not session["running"]:
            self.manager.store.append_event(
                "item/completed",
                item["threadId"],
                {
                    "item": {
                        "id": item["itemId"],
                        "type": "user_shell",
                        "status": "failed" if session["returncode"] else "completed",
                        "content": item["command"],
                        "output": session["output"],
                        "name": "shell",
                        "isError": bool(session["returncode"]),
                        "metadata": {"sessionId": session_id, "returncode": session["returncode"]},
                    }
                },
            )
            item["completed"] = True
            self._terminal_items.pop(session_id, None)

    def _watch_terminal(self, session_id: str) -> None:
        while self.terminals.read(session_id, 0)["running"]:
            self._sync_terminal_item(session_id)
            time.sleep(0.05)
        if reader := self.terminals.sessions[session_id].reader:
            reader.join(1)
        self._sync_terminal_item(session_id)

    def _codex_thread_read(
        self, thread_id: str, *, include_turns: bool = False, include_items: bool = False
    ) -> dict[str, Any]:
        result = self.manager.read_thread(
            thread_id, include_turns=include_turns, include_items=include_items
        )
        thread = self.manager.store.get_thread(thread_id)
        raw_items = result.get("items", [])
        item_pairs = [
            (item, wire)
            for item in raw_items
            if (wire := item_to_codex(item, cwd=thread.cwd)) is not None
        ]
        items = [wire for _, wire in item_pairs]
        items_by_turn: dict[str, list[dict[str, Any]]] = {}
        for raw, wire in item_pairs:
            turn_id = str(raw.get("metadata", {}).get("turnId", ""))
            if turn_id:
                items_by_turn.setdefault(turn_id, []).append(wire)
        turns = [
            turn_to_codex(turn, items=items_by_turn.get(turn.id, []))
            for turn in self.manager.store.turns(thread_id)
        ]
        response: dict[str, Any] = {
            "thread": thread_to_codex(thread, turns=turns if include_turns else None),
            "model": thread.model,
            "permissionProfile": thread.permission_profile,
            "usage": result["usage"],
        }
        if include_turns:
            response["turns"] = turns
        if include_items:
            response["items"] = items
        return response

    @staticmethod
    def _untracked_patch(cwd: Path, paths: list[str], maximum: int) -> tuple[str, bool]:
        chunks = []
        size = 0
        truncated = False
        for relative in paths:
            path = (cwd / relative).resolve()
            if not path.is_file() or not path.is_relative_to(cwd.resolve()):
                continue
            try:
                content = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                content = "Binary file"
            lines = content.splitlines()
            chunk = (
                f"diff --git a/{relative} b/{relative}\nnew file mode 100644\n--- /dev/null\n+++ b/{relative}\n"
                f"@@ -0,0 +1,{len(lines)} @@\n"
                + "\n".join(f"+{line}" for line in lines)
                + "\n"
            )
            if size + len(chunk) > maximum:
                truncated = True
                break
            chunks.append(chunk)
            size += len(chunk)
        return "".join(chunks), truncated

    def _model_status(self, thread, agent) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        events = self.manager.store.events(thread.id)
        turns = self.manager.store.turns(thread.id)
        last_turn = turns[-1] if turns else None
        turn_events = [event for event in events if not last_turn or event.turn_id == last_turn.id]
        responses = [event.data.get("response", {}) for event in turn_events if event.type == "item/model_response"]
        latest_response = responses[-1] if responses else {}
        raw = latest_response.get("raw_response", latest_response)
        raw = raw if isinstance(raw, dict) else {}
        config = getattr(getattr(agent, "model", None), "config", None)
        capabilities = getattr(config, "capabilities", {})
        if hasattr(capabilities, "model_dump"):
            capabilities = capabilities.model_dump(mode="json")
        model_kwargs = getattr(config, "model_kwargs", {}) if config else {}
        if not config:
            model_kwargs = {
                **(
                    {
                        "reasoning": {
                            **({"effort": thread.reasoning_effort} if thread.reasoning_effort else {}),
                            **({"summary": thread.reasoning_summary} if thread.reasoning_summary else {}),
                        }
                    }
                    if thread.reasoning_effort or thread.reasoning_summary
                    else {}
                ),
                **({"service_tier": thread.service_tier} if thread.service_tier is not None else {}),
            }
        safe_options = {
            key: value
            for key, value in model_kwargs.items()
            if key
            in {
                "background",
                "max_output_tokens",
                "parallel_tool_calls",
                "reasoning",
                "service_tier",
                "store",
                "temperature",
                "text",
                "tool_choice",
                "top_p",
                "truncation",
            }
        }
        configured = thread.model or getattr(config, "model_name", "")
        resolved = raw.get("model") or configured
        response = {
            "id": latest_response.get("response_id") or raw.get("id", ""),
            "status": latest_response.get("status") or raw.get("status", ""),
            "createdAt": raw.get("created_at"),
            "completedAt": raw.get("completed_at"),
            "serviceTier": raw.get("service_tier"),
            "reasoning": raw.get("reasoning"),
            "text": raw.get("text"),
            "parallelToolCalls": raw.get("parallel_tool_calls"),
            "store": raw.get("store"),
            "background": raw.get("background"),
            "maxOutputTokens": raw.get("max_output_tokens"),
            "temperature": raw.get("temperature"),
            "topP": raw.get("top_p"),
            "truncation": raw.get("truncation"),
            "incompleteDetails": latest_response.get("incomplete_details") or raw.get("incomplete_details"),
            "error": raw.get("error"),
            "usage": latest_response.get("usage") or raw.get("usage") or {},
        }
        started = sum(event.type == "model/call_started" for event in turn_events)
        accepted = sum(event.type == "model/call_completed" for event in turn_events) or len(responses)
        failed = [event for event in turn_events if event.type == "model/call_failed"]
        protocol_rejected = sum(event.data.get("failureKind", "protocol") == "protocol" for event in failed)
        request_failed = sum(event.data.get("failureKind") == "request" for event in failed)
        reported_calls = int((last_turn.usage if last_turn else {}).get("modelCalls", 0))
        calls = {
            "turn": max(started, reported_calls, accepted + len(failed)),
            "accepted": accepted,
            "rejected": protocol_rejected or max(0, reported_calls - accepted - request_failed),
            "inFlight": max(0, started - accepted - len(failed)),
            "thread": sum(event.type == "model/call_started" for event in events)
            or sum(int(turn.usage.get("modelCalls", 0)) for turn in turns),
        }
        tool_completed = [event for event in turn_events if event.type == "item/tool_completed"]
        approvals = [event for event in turn_events if event.type == "approval/resolved"]
        activity = {
            "modelRequests": {
                "started": started,
                "succeeded": accepted,
                "failed": request_failed,
                "inFlight": max(0, started - accepted - len(failed)),
            },
            "protocol": {"accepted": accepted, "rejected": protocol_rejected},
            "tools": {
                "started": sum(event.type == "item/tool_started" for event in turn_events),
                "succeeded": sum(
                    not event.data.get("isError") and event.data.get("status") != "failed"
                    for event in tool_completed
                ),
                "failed": sum(
                    bool(event.data.get("isError")) or event.data.get("status") == "failed"
                    for event in tool_completed
                ),
            },
            "approvals": {
                "requested": sum(event.type == "approval/required" for event in turn_events),
                "approved": sum(event.data.get("decision") == "approve" for event in approvals),
                "rejected": sum(event.data.get("decision") != "approve" for event in approvals),
            },
        }
        return (
            {
                "configured": configured,
                "resolved": resolved,
                "provider": type(getattr(agent, "model", None)).__name__ if agent else "",
                "stateMode": getattr(config, "state_mode", ""),
                "costTracking": getattr(config, "cost_tracking", ""),
                "streaming": bool(getattr(agent.config, "streaming", False)) if agent else None,
                "capabilities": capabilities if isinstance(capabilities, dict) else {},
                "requestOptions": safe_options,
                "response": response,
            },
            calls,
            activity,
        )

    def handle(
        self, request: object, *, connection: AppServerConnection | None = None
    ) -> dict[str, Any] | None:
        connection = connection or self._default_connection
        if not isinstance(request, dict):
            return self._error(None, -32600, "Invalid Request")
        if "method" not in request and "id" in request:
            self._handle_server_response(connection, request)
            return None
        request_id = request.get("id")
        if (
            request.keys() - {"jsonrpc", "id", "method", "params"}
            or request.get("jsonrpc", "2.0") != "2.0"
            or not isinstance(request.get("method"), str)
            or ("id" in request and (isinstance(request_id, bool) or not isinstance(request_id, (int, str))))
        ):
            return self._error(request_id, -32600, "Invalid Request")
        params = request.get("params", {})
        if params is None:
            params = {}
        if request_id is None:
            try:
                validate_client_notification_params(request["method"], params)
            except ValueError:
                return None
            if request["method"] == "initialized" and connection.configured:
                connection.initialized = True
                self._deliver_pending_approvals(connection)
            return None
        if connection.enforce_handshake:
            if request["method"] == "initialize" and connection.configured:
                return self._error(request_id, -32600, "Already initialized")
            if request["method"] != "initialize" and not connection.configured:
                return self._error(request_id, -32600, "Not initialized")
        try:
            validate_rpc_params(request["method"], params)
        except ValueError as error:
            return self._error(request_id, -32602, str(error))
        try:
            with span("hekgemi.rpc", method=request["method"]):
                if request["method"] == "turn/start":
                    self._thread_connections[params["threadId"]] = connection
                result = self.dispatch(request["method"], params)
        except RpcError as error:
            return self._error(request_id, error.code, error.message, error.data)
        except KeyError as error:
            return self._error(request_id, -32004, f"Resource not found: {error.args[0]}")
        except (RuntimeError, ValueError) as error:
            return self._error(request_id, -32009, str(error))
        except Exception as error:
            return self._error(request_id, -32603, str(error) or type(error).__name__)
        try:
            validate_rpc_result(request["method"], result)
        except ValueError as error:
            return self._error(request_id, -32603, f"Invalid server result: {error}")
        if request["method"] == "initialize":
            connection.configure(params)
        return {"id": request_id, "result": result}

    @staticmethod
    def _error(request_id: Any, code: int, message: str, data: Any = None) -> dict[str, Any]:
        error = {"code": code, "message": message}
        if data is not None:
            error["data"] = data
        return {"id": request_id, "error": error}

    def dispatch(self, method: str, params: dict[str, Any]) -> Any:
        if method == "initialize":
            return {
                "userAgent": "HekGemi/0.1",
                "codexHome": str(self.manager.store.root),
                "platformFamily": "windows" if sys.platform == "win32" else "unix",
                "platformOs": platform.system().lower(),
                "protocolVersion": self.protocol_version,
                "serverInfo": {"name": "HekGemi", "version": "0.1"},
                "capabilities": {
                    "maturity": {
                        "threads": "stable",
                        "sandbox": "stable",
                        "tui": "beta",
                        "desktop": "beta",
                        "ide": "beta",
                        "plugins": "beta",
                        "subagents": "beta",
                        "browser": "beta",
                        "computerUse": "experimental",
                    },
                    "threads": True,
                    "turns": True,
                    "eventReplay": True,
                    "fork": True,
                    "compaction": True,
                    "responses": {
                        "stateless": True,
                        "previousResponseId": True,
                        "conversation": True,
                        "streaming": True,
                        "parallelToolCalls": True,
                    },
                    "usage": {"turn": True, "thread": True, "globalLimits": True},
                    "sandbox": {
                        "profiles": ["read-only", "workspace-write", "danger-full-access"],
                        "approvalScopes": ["once", "turn", "thread"],
                    },
                    "extensions": {"skills": True, "hooks": True, "plugins": True, "mcp": True},
                    "terminal": {"pty": True, "background": True},
                    "automation": {"local": True, "persistent": True},
                    "browser": {"playwright": True, "computerUse": "experimental"},
                    "attachments": ["text", "file", "image"],
                    "commands": command_specs(),
                },
            }
        if method == "thread/start":
            permission_profile = params.get("permissionProfile", "workspace-write")
            if permission_profile == "danger-full-access" and not params.get("confirmed"):
                raise ValueError("danger-full-access requires explicit confirmation")
            approval_policy = "never" if permission_profile == "danger-full-access" else "on-request"
            return {
                "thread": thread_to_codex(
                    self.manager.create_thread(
                        Path(params.get("cwd") or Path.cwd()),
                        name=params.get("name", ""),
                        model=params.get("model", ""),
                        permission_profile=permission_profile,
                        approval_policy=approval_policy,
                    )
                )
            }
        if method == "thread/resume":
            result = self._codex_thread_read(params["threadId"], include_turns=True, include_items=True)
            events = self.manager.store.events(params["threadId"])
            result["events"] = [event.to_dict() for event in events]
            result["cursor"] = events[-1].seq if events else 0
            result["pendingApprovals"] = (
                self.manager.approvals.pending(params["threadId"]) if self.manager.approvals else []
            )
            return result
        if method == "thread/read":
            return self._codex_thread_read(
                params["threadId"],
                include_turns=bool(params.get("includeTurns")),
                include_items=bool(params.get("includeItems")),
            )
        if method == "thread/status":
            thread = self.manager.store.get_thread(params["threadId"])
            agent = getattr(self.manager.executor, "get_agent", lambda _: None)(thread.id)
            environment = getattr(agent, "env", None)
            mode = (
                "plan"
                if thread.collaboration_mode == "plan"
                or agent
                and getattr(agent.config, "plan_mode", False)
                else "work"
            )
            sandbox = environment.status() if environment and hasattr(environment, "status") else {
                "sandboxMode": thread.permission_profile,
                "sandboxBackend": "not-started",
                "sandboxDegraded": None,
                "networkAccess": thread.network_access,
            }
            branch = subprocess.run(
                ["git", "branch", "--show-current"],
                cwd=thread.cwd,
                text=True,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
            )
            model, calls, activity = self._model_status(thread, agent)
            return self._codex_thread_read(thread.id) | {
                "mode": mode,
                "maturity": "beta",
                "model": model,
                "calls": calls,
                "activity": activity,
                "sandbox": sandbox
                | {
                    "writableRoots": [thread.cwd] if thread.permission_profile != "read-only" else [],
                },
                "git": {"branch": branch.stdout.strip() if branch.returncode == 0 else ""},
            }
        if method == "thread/list":
            data = []
            for thread in self.manager.list_threads(
                archived=params.get("archived", False),
                search=params.get("searchTerm", ""),
            ):
                value = thread_to_codex(thread)
                if (
                    value["status"]["type"] == "active"
                    and self.manager.approvals
                    and self.manager.approvals.pending(str(thread["id"]))
                ):
                    value["status"]["activeFlags"] = ["waitingForApproval"]
                data.append(value)
            return {"data": data}
        if method == "thread/fork":
            return {
                "thread": thread_to_codex(
                    self.manager.fork(
                        params["threadId"],
                        last_turn_id=params.get("lastTurnId"),
                        before_turn_id=params.get("beforeTurnId"),
                    )
                )
            }
        if method == "thread/name/set":
            return {"thread": thread_to_codex(self.manager.set_name(params["threadId"], params["name"]))}
        if method == "thread/goal/set":
            return {"thread": thread_to_codex(self.manager.set_goal(params["threadId"], params["goal"]))}
        if method == "thread/goal/get":
            thread = self.manager.store.get_thread(params["threadId"])
            return {"goal": thread.goal}
        if method == "thread/goal/clear":
            return {"thread": thread_to_codex(self.manager.set_goal(params["threadId"], ""))}
        if method == "thread/permissions/set":
            return {
                "thread": thread_to_codex(
                    self.manager.set_permissions(
                        params["threadId"],
                        params["permissionProfile"],
                        confirmed=bool(params.get("confirmed")),
                    )
                )
            }
        if method == "thread/model/set":
            return {"thread": thread_to_codex(self.manager.set_model(params["threadId"], params["model"]))}
        if method == "thread/archive":
            return {"thread": thread_to_codex(self.manager.archive(params["threadId"]))}
        if method == "thread/unarchive":
            return {"thread": thread_to_codex(self.manager.unarchive(params["threadId"]))}
        if method == "thread/delete":
            self.manager.delete(params["threadId"])
            return {}
        if method == "thread/compact/start":
            self.manager.compact(params["threadId"])
            return {}
        if method == "thread/events/list":
            return {
                "data": [
                    event.to_dict()
                    for event in self.manager.store.events(params["threadId"], after=int(params.get("after", 0)))
                ]
            }
        if method == "turn/start":
            try:
                user_input = normalize_user_input(params["input"])
            except ValueError as error:
                raise RpcError(-32602, str(error)) from error
            context = {
                key: params[key]
                for key in (
                    "cwd",
                    "model",
                    "permissions",
                    "approvalPolicy",
                    "sandboxPolicy",
                    "effort",
                    "summary",
                    "serviceTier",
                    "personality",
                    "clientUserMessageId",
                    "responsesapiClientMetadata",
                    "additionalContext",
                    "environments",
                    "runtimeWorkspaceRoots",
                    "approvalsReviewer",
                    "outputSchema",
                    "collaborationMode",
                    "multiAgentMode",
                )
                if key in params
            }
            try:
                turn = self.manager.start_turn(
                    params["threadId"],
                    user_input,
                    background=True,
                    context_overrides=context,
                )
            except ValueError as error:
                raise RpcError(-32602, str(error)) from error
            return {"turn": turn_to_codex(turn)}
        if method == "turn/steer":
            try:
                return {
                    "turnId": self.manager.steer_turn(
                        params["threadId"],
                        params["input"],
                        expected_turn_id=params["expectedTurnId"],
                        client_user_message_id=params.get("clientUserMessageId"),
                        responses_metadata=params.get("responsesapiClientMetadata"),
                        additional_context=params.get("additionalContext"),
                    )
                }
            except ValueError as error:
                raise RpcError(-32602, str(error)) from error
        if method == "turn/interrupt":
            self.manager.interrupt_turn(params["threadId"], params["turnId"])
            return {}
        if method == "turn/read":
            return {"turn": turn_to_codex(self.manager.store.get_turn(params["turnId"]))}
        if method == "turn/list":
            return {"data": [turn_to_codex(turn) for turn in self.manager.store.turns(params["threadId"])]}
        if method == "approval/resolve":
            try:
                return self._resolve_approval(
                    params["threadId"],
                    params["requestId"],
                    params["decision"],
                    params.get("comment", ""),
                    params.get("scope", "once"),
                )
            except RuntimeError as error:
                raise RpcError(-32009, str(error)) from error
        if method == "approval/list":
            return {
                "data": self.manager.approvals.pending(params.get("threadId", ""))
                if self.manager.approvals
                else []
            }
        if method == "client/command/list":
            return {"data": command_specs()}
        if method == "client/command":
            spec = resolve_command(params["command"])
            thread = self.manager.store.get_thread(params["threadId"])
            if thread.status.value not in spec.states:
                raise RpcError(-32011, f"{spec.name} is unavailable while the thread is {thread.status.value}")
            if spec.handler == "unavailable":
                raise RpcError(-32012, f"{spec.name} is not implemented", {"maturity": spec.maturity})
            if spec.handler != "agent":
                raise RpcError(-32012, f"{spec.name} is handled by the client or a dedicated RPC method")
            if spec.name in {"/plan", "/work"}:
                self.manager.set_collaboration_mode(
                    params["threadId"], "plan" if spec.name == "/plan" else "default"
                )
            else:
                agent = getattr(self.manager.executor, "get_agent", lambda _: None)(params["threadId"])
                if not agent or not agent.handle_command(spec.name):
                    raise RpcError(-32012, f"{spec.name} requires an initialized compatible agent")
            event = self.manager.store.append_event(
                "client/command",
                params["threadId"],
                {"command": spec.name, "argument": params.get("argument", "")},
            )
            return {"accepted": True, "handled": True, "command": spec.name, "event": event.to_dict()}
        if method == "git/diff":
            return self._workspace_diff(
                params["threadId"],
                max_bytes=int(params.get("maxBytes", 2_000_000)),
            )
        if method == "git/action":
            action = str(params.get("action") or "")
            paths = [str(path) for path in params.get("paths", [])]
            if action in {"accept", "reject"}:
                try:
                    return self._decide_workspace_changes(
                        params["threadId"],
                        action,
                        paths,
                        confirmed=bool(params.get("confirmed")),
                    )
                except ValueError as error:
                    raise RpcError(-32602, str(error)) from error
            return self.manager.git_action(
                params["threadId"],
                action,
                paths,
                confirmed=bool(params.get("confirmed")),
            )
        if method in {"workspace/list", "workspace/read", "workspace/write", "workspace/import"}:
            thread_cwd = None
            if params.get("threadId"):
                thread_cwd = self.manager.store.get_thread(params["threadId"]).cwd
            try:
                root = resolve_workspace_root(thread_cwd=thread_cwd, cwd=params.get("cwd"))
                if method == "workspace/list":
                    return list_workspace(root, params.get("path"))
                if method == "workspace/import":
                    return import_files_into_workspace(
                        root,
                        list(params.get("files") or []),
                        dest=str(params.get("dest") or ""),
                    )
                if method == "workspace/write":
                    expected = params.get("expectedMtime")
                    return write_workspace(
                        root,
                        params["path"],
                        str(params.get("content") or ""),
                        expected_mtime=float(expected) if expected is not None else None,
                    )
                return read_workspace(
                    root,
                    params["path"],
                    offset=int(params.get("offset", 0)),
                    limit=int(params.get("limit", 0) or 512_000),
                )
            except ValueError as error:
                raise RpcError(-32602, str(error)) from error
            except OSError as error:
                raise RpcError(-32020, f"Workspace I/O failed: {error}") from error
        if method == "workspace/pickDirectory":
            try:
                path = pick_directory(str(params.get("initial") or ""))
            except ValueError as error:
                raise RpcError(-32021, str(error)) from error
            return {"path": path}
        if method == "workspace/pickFiles":
            try:
                paths = pick_files(
                    initial=str(params.get("initial") or ""),
                    multiple=bool(params.get("multiple", True)),
                )
            except ValueError as error:
                raise RpcError(-32021, str(error)) from error
            return {"paths": paths}
        if method == "workspace/importFromDialog":
            thread_cwd = None
            if params.get("threadId"):
                thread_cwd = self.manager.store.get_thread(params["threadId"]).cwd
            try:
                root = resolve_workspace_root(thread_cwd=thread_cwd, cwd=params.get("cwd"))
                paths = pick_files(initial=str(params.get("initial") or root), multiple=True)
                if not paths:
                    return {"root": str(root), "written": [], "cancelled": True}
                result = import_local_paths(root, paths, dest=str(params.get("dest") or ""))
                return {**result, "cancelled": False}
            except ValueError as error:
                raise RpcError(-32602, str(error)) from error
            except OSError as error:
                raise RpcError(-32020, f"Workspace I/O failed: {error}") from error
        if method == "review/start":
            turn, review_thread_id = self.manager.start_review(
                params["threadId"],
                params["target"],
                params.get("delivery") or "inline",
            )
            return {
                "turn": turn_to_codex(turn),
                "reviewThreadId": review_thread_id,
            }
        if method == "agent/spawn":
            return {
                "thread": thread_to_codex(
                    self.manager.spawn_agent(
                        params["threadId"],
                        params["task"],
                        role=params.get("role", "explorer"),
                        worktree=params.get("worktree"),
                    )
                )
            }
        if method == "agent/list":
            return {"data": self.manager.agent_status(params["threadId"])}
        if method == "agent/wait":
            return self.manager.wait_agent(params["childThreadId"], params.get("timeout"))
        if method == "agent/steer":
            turn = self.manager.store.active_turn(params["childThreadId"])
            if turn is None:
                raise ValueError("no active turn to steer")
            return {
                "turnId": self.manager.steer_turn(
                    params["childThreadId"], params["input"], expected_turn_id=turn.id
                )
            }
        if method == "agent/interrupt":
            return {"thread": thread_to_codex(self.manager.interrupt_agent(params["childThreadId"]))}
        if method == "agent/close":
            return {"thread": thread_to_codex(self.manager.close_agent(params["childThreadId"]))}
        if method == "skills/list":
            cwd = Path(params["cwd"]) if params.get("cwd") else None
            return {"data": self.extensions.skills(cwd)}
        if method == "skills/read":
            cwd = Path(params["cwd"]) if params.get("cwd") else None
            return {"skill": self.extensions.read_skill(params["name"], cwd)}
        if method == "hooks/list":
            cwd = Path(params["cwd"]) if params.get("cwd") else None
            return {"data": self.extensions.hooks(cwd)}
        if method == "plugin/list":
            return {"data": self.extensions.plugins()}
        if method == "plugin/install":
            return {"plugin": self.extensions.install_plugin(params.get("source") or params["path"])}
        if method == "plugin/uninstall":
            self.extensions.uninstall_plugin(params["name"])
            return {}
        if method == "mcpServer/configure":
            self.extensions.configure_mcp(params["name"], params["config"])
            return {}
        if method == "mcpServer/remove":
            self.extensions.remove_mcp(params["name"])
            return {}
        if method == "mcpServerStatus/list":
            return {"data": self.extensions.mcp_status()}
        if method == "mcpServer/tools/list":
            return {"data": self.extensions.list_mcp_tools(params["name"])}
        if method == "mcpServer/resources/list":
            return {"data": self.extensions.list_mcp_resources(params["name"])}
        if method == "mcpServer/resource/read":
            return {"resource": self.extensions.read_mcp_resource(params["name"], params["uri"])}
        if method == "mcpServer/prompts/list":
            return {"data": self.extensions.list_mcp_prompts(params["name"])}
        if method == "mcpServer/prompt/get":
            return {
                "prompt": self.extensions.get_mcp_prompt(
                    params["name"], params["prompt"], params.get("arguments", {})
                )
            }
        if method == "mcpServer/tool/call":
            return {
                "result": self.extensions.call_mcp_tool(
                    params["name"], params["tool"], params.get("arguments", {})
                )
            }
        if method == "command/exec":
            thread = self.manager.store.get_thread(params["threadId"])
            command = str(params.get("command") or "")
            from minisweagent.control_plane import guard_shell_command
            from minisweagent.shell_hang_guard import guard_windows_shell_hang

            if blocked := guard_shell_command(command):
                raise RpcError(-32030, blocked)
            if blocked := guard_windows_shell_hang(command):
                raise RpcError(-32030, blocked)
            cwd = Path(params.get("cwd") or thread.cwd).resolve()
            if not cwd.is_relative_to(Path(thread.cwd).resolve()):
                raise ValueError("Terminal cwd is outside the thread workspace")
            session = self.terminals.exec(
                command,
                cwd,
                pty=bool(params.get("pty", True)),
                mode=thread.permission_profile,
                network_access=bool(params.get("networkAccess", False)),
            )
            item_id = new_id()
            self._terminal_items[session["id"]] = {
                "threadId": thread.id,
                "itemId": item_id,
                "command": command,
                "offset": 0,
                "completed": False,
            }
            self.manager.store.append_event(
                "item/started",
                thread.id,
                {
                    "item": {
                        "id": item_id,
                        "type": "user_shell",
                        "status": "running",
                        "content": command,
                        "name": "shell",
                        "metadata": {"sessionId": session["id"]},
                    }
                },
            )
            threading.Thread(
                target=self._watch_terminal,
                args=(session["id"],),
                daemon=True,
                name=f"hekgemi-terminal-{session['id'][:8]}",
            ).start()
            return {"session": session}
        if method == "command/read":
            return {"session": self.terminals.read(params["sessionId"], int(params.get("offset", 0)))}
        if method == "command/write":
            return {"session": self.terminals.write(params["sessionId"], params["data"])}
        if method == "command/resize":
            return {
                "session": self.terminals.resize(params["sessionId"], params["rows"], params["columns"])
            }
        if method == "command/terminate":
            return {"session": self.terminals.terminate(params["sessionId"])}
        if method == "command/list":
            return {"data": self.terminals.list()}
        if method == "automation/list":
            return {"data": self.automations.list()}
        if method == "automation/create":
            return {
                "automation": self.automations.create(
                    params["prompt"],
                    Path(params.get("cwd") or Path.cwd()),
                    run_at=params.get("runAt"),
                    interval_seconds=float(params.get("intervalSeconds", 0)),
                    permission_profile=params.get("permissionProfile", "workspace-write"),
                    thread_id=params.get("threadId", ""),
                )
            }
        if method == "automation/delete":
            self.automations.delete(params["automationId"])
            return {}
        if method == "browser/action":
            arguments = dict(params)
            action = arguments.pop("action")
            if action.startswith("computer_") and not arguments.pop("experimentalEnabled", False):
                raise ValueError("Computer Use is experimental and must be explicitly enabled")
            return {"result": self.browser.action(action, **arguments)}
        if method == "memory/read":
            return {"data": self.memory.read()}
        if method == "memory/write":
            return {"data": self.memory.write(params["key"], params["value"], consent=bool(params.get("consent")))}
        if method == "memory/delete":
            return {"data": self.memory.delete(params["key"])}
        if method == "config/read":
            cwd = Path(params.get("cwd") or Path.cwd())
            snapshot = load_config(self.manager.store.root, cwd, profile=params.get("profile", ""))
            return {
                "config": snapshot.data,
                "cwd": str(cwd.resolve()),
                "sources": list(snapshot.sources),
                "projectTrusted": snapshot.project_trusted,
            }
        if method in {"config/value/write", "config/batchWrite"}:
            cwd = Path(params.get("cwd") or Path.cwd())
            values = params.get("values")
            if values is None:
                values = params["value"]
                for key in reversed(params["key"].split(".")):
                    values = {key: values}
            path = write_config_values(
                self.manager.store.root, cwd, values, scope=params.get("scope", "user")
            )
            return {"path": str(path)}
        if method == "doctor":
            return run_doctor(self.manager.store.root, Path(params.get("cwd") or Path.cwd()))
        raise RpcError(-32601, f"Method not found: {method}")

    def serve_stdio(self) -> None:
        write_lock = threading.Lock()
        connection = self.connect()

        def write(message: dict[str, Any]) -> None:
            with write_lock:
                sys.stdout.write(json.dumps(message, ensure_ascii=False) + "\n")
                sys.stdout.flush()

        unsubscribe = connection.subscribe(write)
        try:
            for line in sys.stdin:
                try:
                    request = json.loads(line)
                    if response := connection.handle(request):
                        write(response)
                except json.JSONDecodeError as error:
                    write(self._error(None, -32700, "Parse error", str(error)))
        finally:
            unsubscribe()

    def serve_unix(self, path: Path) -> None:
        if not hasattr(socket, "AF_UNIX"):
            raise RuntimeError("Unix sockets are not supported on this platform")
        path = path.expanduser().resolve()
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if not stat.S_ISSOCK(path.stat().st_mode):
                raise RuntimeError(f"Refusing to replace a non-socket path: {path}")
            path.unlink()
        app = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self) -> None:
                lock = threading.Lock()
                connection = app.connect()

                def write(message: dict[str, Any]) -> None:
                    with lock:
                        self.wfile.write((json.dumps(message, ensure_ascii=False) + "\n").encode())
                        self.wfile.flush()

                unsubscribe = connection.subscribe(write)
                try:
                    for raw_line in self.rfile:
                        try:
                            if response := connection.handle(json.loads(raw_line)):
                                write(response)
                        except json.JSONDecodeError as error:
                            write(app._error(None, -32700, "Parse error", str(error)))
                finally:
                    unsubscribe()

        class Server(socketserver.ThreadingUnixStreamServer):
            daemon_threads = True

        try:
            with Server(str(path), Handler) as server:
                server.serve_forever()
        finally:
            path.unlink(missing_ok=True)

    async def serve_websocket(self, host: str, port: int, *, bearer_token: str = "") -> None:
        if host not in {"127.0.0.1", "localhost", "::1"} and not bearer_token:
            raise ValueError("A bearer token is required for non-loopback WebSocket listeners")
        try:
            from websockets.asyncio.server import serve
        except ImportError as error:
            raise RuntimeError("Install the web extra to use WebSocket transport") from error
        app = self

        async def connection(websocket) -> None:
            if bearer_token and websocket.request.headers.get("Authorization") != f"Bearer {bearer_token}":
                await websocket.close(code=1008, reason="Unauthorized")
                return
            loop = asyncio.get_running_loop()
            queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
            session = app.connect()

            def notify(message: dict[str, Any]) -> None:
                loop.call_soon_threadsafe(queue.put_nowait, message)

            async def sender() -> None:
                while (message := await queue.get()) is not None:
                    await websocket.send(json.dumps(message, ensure_ascii=False))

            unsubscribe = session.subscribe(notify)
            send_task = asyncio.create_task(sender())
            try:
                async for raw_message in websocket:
                    try:
                        if response := session.handle(json.loads(raw_message)):
                            await queue.put(response)
                    except json.JSONDecodeError as error:
                        await queue.put(app._error(None, -32700, "Parse error", str(error)))
            finally:
                unsubscribe()
                await queue.put(None)
                await send_task

        async with serve(connection, host, port):
            await asyncio.Future()


def create_app_server(home: Path, executor=None) -> AppServer:
    return AppServer(ThreadManager(ThreadStore(home), executor))
