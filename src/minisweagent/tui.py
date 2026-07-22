"""Textual client for the canonical HekGemi app-server protocol."""

import asyncio
import json
import os
import queue
import subprocess
import sys
import threading
import time
from collections import Counter, deque
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol
from uuid import uuid4

from textual import events, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.content import Content
from textual.message import Message
from textual.screen import ModalScreen
from textual.widgets import Button, Footer, Header, Input, Label, OptionList, Static, TextArea
from textual.widgets.option_list import Option

from minisweagent.app_server import AppServer
from minisweagent.clipboard import paste_image_to_temp_png
from minisweagent.codex_input import user_input_text
from minisweagent.commands import COMMAND_SPECS, resolve_command
from minisweagent.runtime import ThreadViewState, ViewItem


@dataclass(frozen=True)
class LocalImageAttachment:
    path: Path
    placeholder: str


@dataclass(frozen=True)
class ComposerSubmission:
    text: str
    images: tuple[LocalImageAttachment, ...] = ()

    @classmethod
    def from_user_input(cls, value: Any) -> "ComposerSubmission":
        if not isinstance(value, list):
            return cls(str(value))
        text_items = [item for item in value if item.get("type") == "text"]
        text = "\n".join(str(item.get("text", "")) for item in text_items)
        placeholders = [
            str(element["placeholder"])
            for item in text_items
            for element in item.get("text_elements", [])
            if element.get("placeholder")
        ]
        images = []
        for index, item in enumerate(item for item in value if item.get("type") == "localImage"):
            placeholder = placeholders[index] if index < len(placeholders) else f"[Image #{index + 1}]"
            if placeholder not in text:
                text = f"{text} {placeholder}".strip()
            images.append(LocalImageAttachment(Path(str(item["path"])), placeholder))
        return cls(text, tuple(images))

    def user_input(self) -> list[dict[str, Any]]:
        items = [{"type": "localImage", "path": str(image.path)} for image in self.images]
        if self.text:
            elements = []
            for image in self.images:
                start = self.text.find(image.placeholder)
                if start >= 0:
                    byte_start = len(self.text[:start].encode())
                    elements.append(
                        {
                            "byteRange": {"start": byte_start, "end": byte_start + len(image.placeholder.encode())},
                            "placeholder": image.placeholder,
                        }
                    )
            items.append({"type": "text", "text": self.text, "text_elements": elements})
        return items


@dataclass(frozen=True)
class ThreadChoice:
    thread: dict[str, Any]
    archived: bool = False


def _notification_thread_id(message: dict[str, Any]) -> str:
    params = message.get("params", {})
    return str(params.get("threadId") or params.get("thread", {}).get("id") or "")


def _normalize_approval_request(message: dict[str, Any]) -> dict[str, Any]:
    method = message.get("method")
    if method not in {"item/commandExecution/requestApproval", "item/fileChange/requestApproval"}:
        return message
    params = dict(message.get("params", {}))
    approval_id = str(params.get("approvalId") or str(message["id"]).removeprefix("approval:"))
    available_decisions = params.get("availableDecisions")
    if not isinstance(available_decisions, list):
        available_decisions = ["accept", "acceptForSession", "decline", "cancel"]
    return message | {
        "params": params
        | {
            "threadId": params["threadId"],
            "turnId": params.get("turnId"),
            "id": approval_id,
            "serverRequestId": message["id"],
            "serverRequestMethod": method,
            "tool": "apply_patch" if method == "item/fileChange/requestApproval" else "shell",
            "commands": [params["command"]] if params.get("command") else [],
            "itemId": params.get("itemId", ""),
            "reason": params.get("reason"),
            "availableDecisions": available_decisions,
        },
    }


def _notification_key(message: dict[str, Any]) -> tuple[str, ...]:
    method = str(message.get("method", ""))
    params = message.get("params", {})
    if method.startswith("item/"):
        item_id = str(params.get("itemId") or params.get("item", {}).get("id") or "")
        return method, item_id, str(params.get("delta", ""))
    if method.startswith("turn/"):
        return method, str(params.get("turn", {}).get("id") or params.get("turnId") or "")
    if method.startswith("approval/"):
        return method, str(params.get("id", ""))
    if method == "error":
        return method, str(params.get("turnId", "")), str(params.get("error", {}).get("message", ""))
    if method == "agent/spawned":
        return method, str(params.get("childThreadId", ""))
    if method.startswith("thread/"):
        return method, _notification_thread_id(message), ""
    return method, _notification_thread_id(message), json.dumps(params, sort_keys=True, ensure_ascii=False)


def _event_notification_keys(event: dict[str, Any]) -> list[tuple[str, ...]]:
    event_type = str(event.get("type", ""))
    data = event.get("data", {})
    thread_id = str(event.get("thread_id", ""))
    turn_id = str(event.get("turn_id") or "")
    if event_type == "thread/started":
        thread = data.get("thread", data)
        return [(event_type, str(thread.get("id", "")), "")]
    if event_type.startswith("thread/"):
        return [(event_type, thread_id, "")]
    if event_type == "turn/started":
        return [(event_type, str(data.get("turn", {}).get("id", turn_id)))]
    if event_type in {"turn/completed", "turn/failed", "turn/interrupted", "turn/limited"}:
        keys = [("turn/completed", turn_id)]
        if data.get("error"):
            keys.append(("error", turn_id, str(data["error"])))
        return keys
    if event_type == "item/delta":
        method = {
            ("assistant_message", "content"): "item/agentMessage/delta",
            ("reasoning", "content"): "item/reasoning/textDelta",
            ("reasoning", "summary"): "item/reasoning/summaryTextDelta",
            ("user_shell", "output"): "item/commandExecution/outputDelta",
        }.get((data.get("type"), data.get("field", "content")))
        return [(method, str(data.get("itemId", "")), str(data.get("delta", "")))] if method else []
    if event_type in {"item/created", "item/started", "item/completed"}:
        item = data.get("item", data)
        if item.get("type") == "tool":
            return []
        item_id = str(item.get("id", event.get("id", "")))
        if event_type == "item/created":
            return [("item/started", item_id, ""), ("item/completed", item_id, "")]
        return [(event_type, item_id, "")]
    if event_type.startswith("item/tool_"):
        method = "item/started" if event_type == "item/tool_started" else "item/completed"
        return [(method, str(data.get("itemId") or f"tool:{data.get('callId', '')}"), "")]
    if event_type.startswith("approval/"):
        return [(event_type, str(data.get("id", "")))]
    if event_type == "agent/spawned":
        return [(event_type, str(data.get("childThreadId", "")))]
    if event_type == "model/call_failed":
        return [("error", turn_id, str(data.get("label") or "Model attempt rejected"))]
    return []


class Composer(TextArea):
    class Submitted(Message):
        def __init__(self, composer: "Composer"):
            super().__init__()
            self.composer = composer

        @property
        def control(self) -> "Composer":
            return self.composer

    class History(Message):
        def __init__(self, direction: int):
            super().__init__()
            self.direction = direction

    async def _on_key(self, event: events.Key) -> None:
        if event.key == "enter":
            event.stop()
            event.prevent_default()
            self.post_message(self.Submitted(self))
        elif event.key == "ctrl+j":
            event.stop()
            event.prevent_default()
            self.insert("\n")
        elif event.key in {"up", "down"} and "\n" not in self.text:
            event.stop()
            event.prevent_default()
            self.post_message(self.History(-1 if event.key == "up" else 1))
        else:
            await super()._on_key(event)


class LocalRpcClient:
    def __init__(self, server: AppServer):
        self.server = server
        self._id = 0
        self.server_info = self.call(
            "initialize",
            clientInfo={"name": "hekgemi-tui", "title": "HekGemi TUI", "version": "0.1"},
            capabilities={"experimentalApi": False, "requestAttestation": False},
        )
        self.notify("initialized")

    def call(self, method: str, **params) -> Any:
        self._id += 1
        response = self.server.handle({"id": self._id, "method": method, "params": params})
        assert response is not None
        if error := response.get("error"):
            raise RuntimeError(error["message"])
        return response["result"]

    def notify(self, method: str, **params) -> None:
        self.server.handle({"method": method, "params": params})

    def respond(self, request_id: int | str, result: dict[str, Any]) -> None:
        self.server.handle({"id": request_id, "result": result})

    def subscribe(self, sink: Callable[[dict[str, Any]], None]) -> Callable[[], None]:
        return self.server.subscribe(sink)

    def close(self) -> None:
        pass


class RpcClient(Protocol):
    def call(self, method: str, **params) -> Any: ...

    def notify(self, method: str, **params) -> None: ...

    def respond(self, request_id: int | str, result: dict[str, Any]) -> None: ...

    def subscribe(self, sink: Callable[[dict[str, Any]], None]) -> Callable[[], None]: ...

    def close(self) -> None: ...


class StdioRpcClient:
    def __init__(self, home: Path, cwd: Path, profile: str = ""):
        command = [
            sys.executable,
            "-m",
            "minisweagent.run.hekgemi",
            "app-server",
            "--transport",
            "stdio",
            "--home",
            str(home),
        ]
        if profile:
            command.extend(["--profile", profile])
        self.process = subprocess.Popen(
            command,
            cwd=cwd,
            env=os.environ | {"MSWEA_SILENT_STARTUP": "1"},
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            bufsize=1,
        )
        self._id = 0
        self._lock = threading.Lock()
        self._pending: dict[int, queue.Queue] = {}
        self._sinks: list[Callable[[dict[str, Any]], None]] = []
        self._server_request_backlog: list[dict[str, Any]] = []
        self._stderr: deque[str] = deque(maxlen=50)
        threading.Thread(target=self._read, daemon=True, name="hekgemi-app-server-reader").start()
        threading.Thread(target=self._read_stderr, daemon=True, name="hekgemi-app-server-stderr").start()
        self.server_info = self.call(
            "initialize",
            clientInfo={"name": "hekgemi-tui", "title": "HekGemi TUI", "version": "0.1"},
            capabilities={"experimentalApi": False, "requestAttestation": False},
        )
        self.notify("initialized")

    def _read(self) -> None:
        assert self.process.stdout is not None
        for line in self.process.stdout:
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                continue
            if "id" in message and "method" in message:
                if self._sinks:
                    for sink in list(self._sinks):
                        sink(message)
                else:
                    self._server_request_backlog.append(message)
            elif "id" in message and message["id"] in self._pending:
                self._pending[message["id"]].put(message)
            elif "method" in message:
                for sink in list(self._sinks):
                    sink(message)
        message = {"error": {"message": self._unavailable_message()}}
        for pending in list(self._pending.values()):
            if pending.empty():
                pending.put(message)

    def _read_stderr(self) -> None:
        assert self.process.stderr is not None
        for line in self.process.stderr:
            self._stderr.append(line.rstrip())

    def _unavailable_message(self) -> str:
        detail = "\n".join(self._stderr)
        return f"App server exited with code {self.process.poll()}{f': {detail}' if detail else ''}"

    def call(self, method: str, **params) -> Any:
        with self._lock:
            if self.process.poll() is not None:
                raise RuntimeError(self._unavailable_message())
            self._id += 1
            request_id = self._id
            pending: queue.Queue = queue.Queue(maxsize=1)
            self._pending[request_id] = pending
            assert self.process.stdin is not None
            try:
                self.process.stdin.write(
                    json.dumps({"id": request_id, "method": method, "params": params}) + "\n"
                )
                self.process.stdin.flush()
            except (BrokenPipeError, OSError, ValueError):
                self._pending.pop(request_id, None)
                raise RuntimeError(self._unavailable_message()) from None
        try:
            response = pending.get(timeout=30)
        except queue.Empty:
            error = "\n".join(self._stderr)
            raise RuntimeError(f"App server did not respond{f': {error}' if error else ''}") from None
        finally:
            self._pending.pop(request_id, None)
        if error := response.get("error"):
            raise RuntimeError(error["message"])
        return response["result"]

    def notify(self, method: str, **params) -> None:
        with self._lock:
            if self.process.poll() is not None:
                raise RuntimeError(self._unavailable_message())
            assert self.process.stdin is not None
            try:
                self.process.stdin.write(json.dumps({"method": method, "params": params}) + "\n")
                self.process.stdin.flush()
            except (BrokenPipeError, OSError, ValueError):
                raise RuntimeError(self._unavailable_message()) from None

    def respond(self, request_id: int | str, result: dict[str, Any]) -> None:
        with self._lock:
            if self.process.poll() is not None:
                raise RuntimeError(self._unavailable_message())
            assert self.process.stdin is not None
            try:
                self.process.stdin.write(json.dumps({"id": request_id, "result": result}) + "\n")
                self.process.stdin.flush()
            except (BrokenPipeError, OSError, ValueError):
                raise RuntimeError(self._unavailable_message()) from None

    def subscribe(self, sink: Callable[[dict[str, Any]], None]) -> Callable[[], None]:
        self._sinks.append(sink)
        for message in self._server_request_backlog:
            sink(message)
        self._server_request_backlog.clear()

        def unsubscribe() -> None:
            if sink in self._sinks:
                self._sinks.remove(sink)

        return unsubscribe

    def close(self) -> None:
        if self.process.poll() is None:
            self.process.terminate()
            self.process.wait(5)


def _fold_output(value: str, *, raw: bool, limit: int = 12) -> str:
    lines = value.splitlines()
    if raw or len(lines) <= limit:
        return value
    hidden = len(lines) - 10
    return "\n".join([*lines[:8], f"... {hidden} lines hidden (Ctrl+O to expand)", *lines[-2:]])


def _format_elapsed(seconds: int) -> str:
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        return f"{seconds // 60}m {seconds % 60:02}s"
    return f"{seconds // 3600}h {(seconds % 3600) // 60:02}m {seconds % 60:02}s"


def _format_duration(milliseconds: Any) -> str:
    if milliseconds is None:
        return ""
    value = float(milliseconds)
    return f"{value / 1000:.1f}s" if value >= 1000 else f"{value:.0f}ms"


def _tool_input(item: ViewItem) -> str:
    if preview := item.metadata.get("inputPreview"):
        return str(preview)
    arguments = item.metadata.get("arguments", {})
    if not isinstance(arguments, dict):
        return ""
    if command := arguments.get("command"):
        return f"$ {command}"
    if patch := arguments.get("patch"):
        files = [
            line.split(": ", 1)[1]
            for line in str(patch).splitlines()
            if line.startswith(("*** Add File: ", "*** Update File: ", "*** Delete File: ", "*** Move to: "))
        ]
        return "patch " + ", ".join(files)
    return " ".join(f"{key}={value}" for key, value in arguments.items())


def _tool_body(item: ViewItem, *, raw: bool) -> str:
    request = _tool_input(item)
    output = _fold_output(str(item.output or item.content or item.summary), raw=raw)
    return "\n".join(part for part in (request, output) if part)


def _exploration_summary(tools: list[ViewItem]) -> str:
    verbs = {"read_file": "Read", "list_files": "List", "search_files": "Search", "view_image": "View"}
    grouped: dict[str, list[str]] = {}
    for tool in tools:
        if tool.name not in verbs:
            return ""
        preview = _tool_input(tool)
        value = preview.partition("path=")[2].partition(" ")[0] or preview
        values = grouped.setdefault(verbs[tool.name], [])
        if value not in values:
            values.append(value)
    return "\n".join(f"└ {verb} {', '.join(values)}" for verb, values in grouped.items())


def _cell_text(title: str, body: Any = "", *, color: str = "white") -> Content:
    return Content.assemble((title, f"bold {color}"), *(("\n", str(body)) if body else ()))


class TranscriptItem(Static):
    can_focus = True

    def __init__(self, item: ViewItem, *, raw: bool = False):
        super().__init__(markup=False, id=f"item-{item.id.replace(':', '-').replace('.', '-')}")
        self.item_id = item.id
        self.raw = raw
        self.set_item(item)

    async def _on_key(self, event: events.Key) -> None:
        if event.key == "enter" and self.detail():
            event.stop()
            event.prevent_default()
            self.open_detail()
        else:
            await super()._on_key(event)

    def on_click(self) -> None:
        self.open_detail()

    def detail(self) -> tuple[str, str] | None:
        return None

    def open_detail(self) -> None:
        if detail := self.detail():
            self.app.push_screen(DetailScreen(*detail))

    def set_item(self, item: ViewItem) -> None:
        titles = {
            "user_message": "you",
            "assistant_message": "assistant",
            "reasoning": "reasoning",
            "tool": item.name or "tool",
            "approval": "approval",
            "review_finding": "review",
            "compaction": "compaction",
            "error": "error",
            "model_attempt": "model attempt",
            "checkpoint": "checkpoint",
            "model_response": "model response",
            "client_command": "client command",
            "user_shell": "shell",
        }
        colors = {
            "user_message": "cyan",
            "assistant_message": "green",
            "reasoning": "magenta",
            "tool": "blue",
            "approval": "yellow",
            "review_finding": "yellow",
            "error": "red",
            "model_attempt": "yellow",
            "user_shell": "cyan",
        }
        body = user_input_text(item.content) if item.type == "user_message" and isinstance(item.content, list) else item.content
        body = body or item.summary or item.output
        if item.type == "tool":
            body = _tool_body(item, raw=self.raw)
        if item.type == "user_shell":
            output = _fold_output(item.output, raw=self.raw) if item.output else ""
            body = "\n".join(part for part in (f"$ {item.content}", output) if part)
        if item.type == "model_attempt" and not self.raw:
            lines = str(body).splitlines()
            if len(lines) > 2:
                body = "\n".join(lines[:2]) + "\n(Ctrl+O to expand)"
        if item.type == "review_finding":
            location = f"{item.metadata.get('file', '')}:{item.metadata.get('start', '')}".strip(":")
            priority = f"P{item.metadata['priority']}" if "priority" in item.metadata else ""
            body = " — ".join(
                filter(None, [priority, item.metadata.get("title", ""), location, item.metadata.get("body", "")])
            )
        status = "" if item.status == "completed" else f" · {item.status}"
        color = (
            "red"
            if item.isError or item.status in {"failed", "rejected"}
            else "yellow"
            if item.status in {"interrupted", "cancelled"}
            else colors.get(item.type, "white")
        )
        self.update(_cell_text(f"{titles.get(item.type, item.type)}{status}", body, color=color))
        active = " active-cell" if item.status in {"in_progress", "running", "started", "pending"} else ""
        failed = " state-failed" if item.isError or item.status in {"failed", "rejected"} else ""
        stopped = " state-stopped" if item.status in {"interrupted", "cancelled"} else ""
        self.set_classes(f"transcript-item type-{item.type.replace('_', '-')}{active}{failed}{stopped}")


class CommandCell(TranscriptItem):
    def set_item(self, item: ViewItem) -> None:
        self.item = item
        command = str(item.content or _tool_input(item)).removeprefix("$ ")
        facts = [str(item.metadata.get("cwd") or ""), item.status]
        if item.metadata.get("returncode") is not None:
            facts.append(f"exit {item.metadata['returncode']}")
        if duration := _format_duration(item.metadata.get("durationMs")):
            facts.append(duration)
        output = _fold_output(str(item.output or ""), raw=self.raw)
        body = "\n".join(part for part in (f"$ {command}", " · ".join(filter(None, facts)), output) if part)
        color = "red" if item.isError or item.status in {"failed", "rejected"} else "cyan"
        self.update(_cell_text("command", body, color=color))
        active = " active-cell" if item.status in {"in_progress", "running", "started"} else ""
        failed = " state-failed" if item.isError or item.status in {"failed", "rejected"} else ""
        self.set_classes(f"transcript-item type-command{active}{failed}")

    def detail(self) -> tuple[str, str]:
        command = str(self.item.content or _tool_input(self.item)).removeprefix("$ ")
        body = "\n".join(
            part
            for part in (
                f"$ {command}",
                f"cwd: {self.item.metadata.get('cwd') or '-'}",
                f"status: {self.item.status}",
                f"exit code: {self.item.metadata.get('returncode')}",
                f"duration: {_format_duration(self.item.metadata.get('durationMs')) or '-'}",
                "",
                str(self.item.output or ""),
            )
            if part != ""
        )
        return "Command", body


class FileChangeCell(TranscriptItem):
    def set_item(self, item: ViewItem) -> None:
        self.item = item
        changes = item.metadata.get("changes", [])
        counts = Counter(
            str(change.get("kind", {}).get("type", "update"))
            for change in changes
            if isinstance(change, dict)
        )
        summary = ", ".join(f"{count} {kind}" for kind, count in counts.items()) or str(item.content or "file changes")
        self.update(_cell_text(f"file change · {item.status}", summary, color="blue"))
        active = " active-cell" if item.status in {"in_progress", "running", "started", "pending"} else ""
        failed = " state-failed" if item.isError or item.status in {"failed", "rejected"} else ""
        self.set_classes(f"transcript-item type-file-change{active}{failed}")

    def detail(self) -> tuple[str, str]:
        changes = self.item.metadata.get("changes", [])
        body = "\n\n".join(
            f"{change.get('kind', {}).get('type', 'update')} {change.get('path', '')}\n{change.get('diff', '')}"
            for change in changes
            if isinstance(change, dict)
        ) or str(self.item.output or self.item.content or "No diff data")
        return "File changes", body


class ReasoningCell(TranscriptItem):
    def set_item(self, item: ViewItem) -> None:
        self.item = item
        text = str(item.summary or item.content or "")
        if item.status not in {"in_progress", "running", "started"}:
            text = (text.splitlines()[0][:200] if text else "Reasoning complete") + "\nEnter to view details"
        self.update(_cell_text(f"reasoning · {item.status}", text, color="magenta"))
        active = " active-cell" if item.status in {"in_progress", "running", "started"} else ""
        self.set_classes(f"transcript-item type-reasoning{active}")

    def detail(self) -> tuple[str, str]:
        return "Reasoning", "\n\n".join(filter(None, [str(self.item.summary), str(self.item.content)]))


class ReviewFindingCell(TranscriptItem):
    def set_item(self, item: ViewItem) -> None:
        self.item = item
        metadata = item.metadata
        location = f"{metadata.get('file', '')}:{metadata.get('start', '')}".strip(":")
        priority = f"P{metadata.get('priority', 2)}"
        self.update(
            _cell_text(
                f"{priority} · {metadata.get('title') or 'Review finding'}",
                location,
                color="yellow",
            )
        )
        self.set_classes("transcript-item type-review-finding")

    def detail(self) -> tuple[str, str]:
        metadata = self.item.metadata
        end = metadata.get("end")
        location = f"{metadata.get('file', '')}:{metadata.get('start', '')}{f'-{end}' if end else ''}".strip(":")
        return str(metadata.get("title") or "Review finding"), f"P{metadata.get('priority', 2)} · {location}\n\n{metadata.get('body') or self.item.content}"


class ApprovalCell(TranscriptItem):
    def set_item(self, item: ViewItem) -> None:
        self.item = item
        tool = item.name or item.metadata.get("tool") or "tool"
        reason = item.metadata.get("reason") or ""
        body = f"{tool} · {reason}" if reason else str(tool)
        self.update(_cell_text(f"approval · {item.status}", body, color="yellow"))
        active = " active-cell" if item.status == "pending" else ""
        self.set_classes(f"transcript-item type-approval{active}")

    def detail(self) -> tuple[str, str]:
        return "Approval", "\n".join(
            filter(
                None,
                [
                    f"tool: {self.item.name or self.item.metadata.get('tool') or '-'}",
                    f"status: {self.item.status}",
                    str(self.item.content or ""),
                    str(self.item.metadata.get("reason") or ""),
                ],
            )
        )


class CompactionCell(TranscriptItem):
    def set_item(self, item: ViewItem) -> None:
        self.item = item
        summary = str(item.summary or item.content or "")
        self.update(_cell_text(f"compaction · {item.status}", summary, color="blue"))
        active = " active-cell" if item.status in {"in_progress", "running", "started"} else ""
        failed = " state-failed" if item.status == "failed" else ""
        self.set_classes(f"transcript-item type-compaction{active}{failed}")

    def detail(self) -> tuple[str, str] | None:
        body = str(self.item.summary or self.item.content or "")
        return ("Context compaction", body) if body else None


def _cell_type(item: ViewItem) -> type[TranscriptItem]:
    if item.type == "user_shell" or item.type == "tool" and item.name == "shell":
        return CommandCell
    if item.type == "tool" and item.name == "apply_patch":
        return FileChangeCell
    return {
        "reasoning": ReasoningCell,
        "review_finding": ReviewFindingCell,
        "approval": ApprovalCell,
        "compaction": CompactionCell,
    }.get(item.type, TranscriptItem)


class DetailScreen(ModalScreen[None]):
    CSS = """
    #detail { width: 90%; height: 85%; border: solid $primary; background: $surface; padding: 1; }
    #detail-body { height: 1fr; }
    """
    BINDINGS = [("escape", "close", "Close")]

    def __init__(self, title: str, body: str):
        super().__init__()
        self.title = title
        self.body = body

    def compose(self) -> ComposeResult:
        with VerticalScroll(id="detail"):
            yield Label(self.title, classes="title", markup=False)
            yield Static(self.body, markup=False, id="detail-body")
            yield Button("Close", id="close-detail", variant="primary")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "close-detail":
            self.dismiss(None)

    def action_close(self) -> None:
        self.dismiss(None)


class ThreadPickerScreen(ModalScreen[ThreadChoice | None]):
    CSS = """
    #thread-picker { width: 92%; height: 88%; border: solid $primary; background: $surface; padding: 1; }
    #thread-filter { margin: 1 0; }
    #thread-options { height: 1fr; }
    #thread-tabs { height: auto; }
    #thread-tabs Button { width: 1fr; }
    """
    BINDINGS = [("escape", "cancel", "Cancel")]

    def __init__(
        self,
        active: list[dict[str, Any]],
        archived: list[dict[str, Any]],
        current_thread_id: str,
        search: str = "",
    ):
        super().__init__()
        self.threads = {False: active, True: archived}
        self.current_thread_id = current_thread_id
        self.search = search
        self.archived = False
        self.filtered_threads: list[dict[str, Any]] = []

    def compose(self) -> ComposeResult:
        with Vertical(id="thread-picker"):
            yield Label("Threads", classes="title")
            with Horizontal(id="thread-tabs"):
                yield Button("Active", id="threads-active", variant="primary")
                yield Button("Archived", id="threads-archived")
            yield Input(value=self.search, placeholder="Filter name, preview, cwd or ID", id="thread-filter")
            yield OptionList(id="thread-options", markup=False)
            yield Button("Cancel", id="threads-cancel")

    def on_mount(self) -> None:
        self._refresh_options()
        self.query_one("#thread-filter", Input).focus()

    def _refresh_options(self) -> None:
        search = self.search.casefold()
        self.filtered_threads = [
            thread
            for thread in self.threads[self.archived]
            if not search
            or search
            in " ".join(
                str(thread.get(key) or "") for key in ("name", "preview", "cwd", "id")
            ).casefold()
        ]
        options = self.query_one("#thread-options", OptionList)
        options.clear_options()
        options.add_options(
            Option(self._label(thread), id=str(thread["id"])) for thread in self.filtered_threads
        )

    def _label(self, thread: dict[str, Any]) -> str:
        thread_id = str(thread["id"])
        cwd = str(thread.get("cwd") or "")
        name = str(thread.get("name") or thread.get("preview") or Path(cwd).name or thread_id[:8])
        status = thread.get("status", {})
        flags = status.get("activeFlags", []) if isinstance(status, dict) else []
        state = "waiting approval" if "waitingForApproval" in flags else "running" if status.get("type") == "active" else "idle"
        current = "* " if thread_id == self.current_thread_id else "  "
        age = _format_elapsed(max(0, int(time.time() - float(thread.get("updatedAt", 0))))) + " ago"
        return f"{current}{name}  [{state}]\n    {cwd} · {age} · {thread_id[:12]}"

    def on_input_changed(self, event: Input.Changed) -> None:
        self.search = event.value
        self._refresh_options()

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        thread = next(item for item in self.filtered_threads if str(item["id"]) == str(event.option.id))
        self.dismiss(ThreadChoice(thread, self.archived))

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "threads-cancel":
            self.dismiss(None)
            return
        self.archived = event.button.id == "threads-archived"
        self.query_one("#threads-active", Button).variant = "default" if self.archived else "primary"
        self.query_one("#threads-archived", Button).variant = "primary" if self.archived else "default"
        self._refresh_options()

    def action_cancel(self) -> None:
        self.dismiss(None)


class ConfirmScreen(ModalScreen[bool]):
    CSS = """
    #confirm { width: 70%; height: auto; border: solid $warning; background: $surface; padding: 2; }
    """

    def __init__(self, message: str):
        super().__init__()
        self.message = message

    def compose(self) -> ComposeResult:
        with VerticalScroll(id="confirm"):
            yield Label(self.message, markup=False)
            with Horizontal():
                yield Button("Cancel", id="confirm-cancel")
                yield Button("Confirm", id="confirm-accept", variant="warning")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "confirm-accept")


class ApprovalScreen(ModalScreen[str | None]):
    CSS = """
    #approval { width: 90%; height: auto; max-height: 90%; border: solid $warning; background: $surface; padding: 1; }
    #approval-command { height: auto; max-height: 4; margin: 1 0; }
    #approval-options { height: auto; max-height: 6; margin-top: 1; }
    """
    BINDINGS = [("escape", "cancel", "Cancel")]

    def __init__(self, approval: dict[str, Any]):
        super().__init__()
        self.approval = approval

    def compose(self) -> ComposeResult:
        command = "\n".join(self.approval.get("commands", [])) or self.approval.get("tool", "tool")
        labels = {
            "accept": "Yes, proceed",
            "acceptForSession": "Yes, and don't ask again for this tool in this session",
            "decline": "No, continue without running it",
            "cancel": "No, and tell Codex what to do differently",
        }
        with VerticalScroll(id="approval"):
            yield Label(
                f"Approve {self.approval.get('tool') or 'tool call'}?",
                classes="title",
                markup=False,
            )
            yield Static(command, markup=False, id="approval-command")
            yield OptionList(
                *(
                    Option(labels[decision], id=decision)
                    for decision in self.approval.get("availableDecisions", labels)
                    if decision in labels
                ),
                id="approval-options",
            )

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        self.dismiss(str(event.option.id))

    def action_cancel(self) -> None:
        self.dismiss(None)


class BacktrackScreen(ModalScreen[tuple[str, str] | None]):
    CSS = """
    #backtrack { width: 90%; height: 85%; border: solid $primary; background: $surface; padding: 1; }
    #backtrack-options { height: 1fr; }
    """
    BINDINGS = [("escape", "cancel", "Cancel")]

    def __init__(self, choices: list[tuple[str, str]]):
        super().__init__()
        self.choices = choices

    def compose(self) -> ComposeResult:
        with Vertical(id="backtrack"):
            yield Label("Edit a previous message on a new branch", classes="title")
            yield OptionList(
                *(Option(prompt.replace("\n", " ")[:200], id=turn_id) for turn_id, prompt in self.choices),
                id="backtrack-options",
                markup=False,
            )
            yield Button("Cancel", id="cancel-backtrack")

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        self.dismiss(self.choices[event.option_index])

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel-backtrack":
            self.dismiss(None)

    def action_cancel(self) -> None:
        self.dismiss(None)


class HekGemiTui(App):
    CSS = """
    #status { height: auto; min-height: 1; color: $text-muted; padding: 0 1; }
    #transcript { height: 1fr; border: solid $primary; padding: 0 1; }
    #active-cell { height: auto; max-height: 40%; display: none; border: solid $accent; padding: 0 1; }
    .transcript-item { width: 100%; height: auto; margin: 0 0 1 0; padding: 0 1; border-left: thick $secondary; }
    .transcript-item:focus { border: solid $accent; }
    .active-cell { background: $boost; }
    .type-error { border-left: thick $error; }
    .type-approval { border-left: thick $warning; }
    .state-failed { border-left: thick $error; }
    .state-stopped { border-left: thick $warning; }
    #approval-actions { height: auto; display: none; }
    #approval-actions Button { width: 100%; }
    #pending-inputs { height: auto; display: none; color: $text-muted; padding: 0 1; }
    #command-hint { height: auto; display: none; color: $text-muted; padding: 0 1; }
    #composer-row { height: 5; }
    #composer { width: 1fr; height: 5; }
    """
    BINDINGS = [
        Binding("ctrl+v", "paste_image", "Paste image", priority=True),
        Binding("ctrl+alt+v", "paste_image", "Paste image", priority=True),
        ("alt+up", "edit_queued", "Edit queued"),
        Binding("ctrl+t", "threads", "Threads", priority=True),
        ("ctrl+o", "toggle_raw", "Expand transcript"),
        ("escape", "backtrack", "Stop / edit previous"),
        ("ctrl+c", "interrupt", "Stop / quit"),
        ("ctrl+d", "quit", "Exit"),
    ]

    def __init__(self, server: AppServer | RpcClient, cwd: Path, thread_id: str = ""):
        super().__init__()
        self.rpc = LocalRpcClient(server) if isinstance(server, AppServer) else server
        self.cwd = cwd.resolve()
        self.thread_id = thread_id
        self.turn_id = ""
        self.state = ThreadViewState()
        self.raw_mode = False
        self._item_widgets: dict[str, TranscriptItem] = {}
        self._ui_thread_id: int | None = None
        self._unsubscribe = lambda: None
        self._hydrating = False
        self._target_thread_id = ""
        self._buffered_events: list[dict[str, Any]] = []
        self._notification_lock = threading.Lock()
        self._activity: dict[str, Any] = {}
        self._backtrack_primed = False
        self._backtrack_thread_id = ""
        self._queued_inputs: dict[str, deque[ComposerSubmission]] = {}
        self._pending_turn_starts: set[str] = set()
        self._turn_ids: dict[str, str] = {}
        self._drafts: dict[str, ComposerSubmission] = {}
        self._draft_images: list[LocalImageAttachment] = []
        self._prompt_history: list[ComposerSubmission] = []
        self._history_index: int | None = None
        self._history_draft = ComposerSubmission("")
        self._quit_primed = False

    def compose(self) -> ComposeResult:
        yield Header()
        yield VerticalScroll(id="transcript")
        yield Vertical(id="active-cell")
        yield Static("starting", id="status", markup=False)
        with Horizontal(id="approval-actions"):
            yield Button("Review approval…", id="review-approval", variant="warning")
        yield Static("", id="pending-inputs", markup=False)
        yield Static("", id="command-hint", markup=False)
        with Horizontal(id="composer-row"):
            yield Composer(id="composer")
            yield Button("Send", id="send", variant="primary")
        yield Footer()

    async def on_mount(self) -> None:
        self._ui_thread_id = threading.get_ident()
        self.set_interval(1, self._refresh_status)
        self._unsubscribe = self.rpc.subscribe(self._notification)
        self._hydrating = True
        try:
            thread_id, snapshot = await asyncio.to_thread(self._load_initial)
            self._finish_hydrate(thread_id, snapshot)
        except Exception as error:
            self._command_error(error)
        self.query_one("#composer", TextArea).focus()

    def _load_initial(self) -> tuple[str, dict[str, Any]]:
        thread_id = self.thread_id
        if not thread_id:
            thread_id = self.rpc.call("thread/start", cwd=str(self.cwd))["thread"]["id"]
        self._target_thread_id = thread_id
        return thread_id, self.rpc.call("thread/resume", threadId=thread_id)

    def on_unmount(self) -> None:
        self._unsubscribe()
        self.rpc.close()

    def _notification(self, message: dict[str, Any]) -> None:
        message = _normalize_approval_request(message)
        if _notification_thread_id(message) not in {self.thread_id, self._target_thread_id}:
            return
        with self._notification_lock:
            if self._hydrating:
                self._buffered_events.append(message)
                return
        if threading.get_ident() == self._ui_thread_id:
            self._apply_notification(message)
        else:
            self.call_from_thread(self._apply_notification, message)

    def _hydrate(self, snapshot: dict[str, Any]) -> None:
        self._hydrating = True
        self.state.load_resume(snapshot)
        with self._notification_lock:
            buffered, self._buffered_events = self._buffered_events, []
            self._hydrating = False
        events = snapshot.get("events", [])
        covered = Counter(
            key
            for event in events[-max(20, len(buffered) * 3) :]
            for key in _event_notification_keys(event)
        )
        for message in buffered:
            key = _notification_key(message)
            if covered[key]:
                covered[key] -= 1
            else:
                self.state.apply_notification(message["method"], message.get("params", {}))
        self._render_all()
        self._refresh_status()

    def _finish_hydrate(self, thread_id: str, snapshot: dict[str, Any]) -> None:
        self.thread_id = thread_id
        self._hydrate(snapshot)
        if cwd := self.state.thread.get("cwd"):
            self.cwd = Path(str(cwd)).resolve()
        running_turn = next(
            (turn for turn in reversed(list(self.state.turns.values())) if turn.get("status") == "running"),
            None,
        )
        self.turn_id = str((running_turn or {}).get("id") or self._turn_ids.get(thread_id, ""))
        self._prompt_history = [
            ComposerSubmission.from_user_input(item.content)
            for item in self.state.visible_items()
            if item.type == "user_message" and item.content and not item.metadata.get("steer")
        ]
        self._restore_submission(self._drafts.pop(thread_id, ComposerSubmission("")))
        self._history_index = None
        self._history_draft = ComposerSubmission("")
        self._target_thread_id = ""
        self._backtrack_primed = False
        self._backtrack_thread_id = ""
        self._refresh_pending_inputs()
        self._load_remote_status()
        self._send_next_queued_input(thread_id)

    def _command_error(self, error: Exception) -> None:
        self._hydrating = False
        self._target_thread_id = ""
        if isinstance(self.rpc, StdioRpcClient) and self.rpc.process.poll() is not None:
            self.state.connection_state = "disconnected"
            self._refresh_status()
        self._write_notice("error", str(error))

    def _apply_event(self, event: dict[str, Any]) -> None:
        self.state.apply_event(event)
        self._render_all()
        if event.get("type") in {"turn/completed", "turn/failed", "turn/interrupted", "turn/limited"}:
            self._load_remote_status()
            self._send_next_queued_input()
        self._refresh_status()

    def _apply_notification(self, message: dict[str, Any]) -> None:
        method = str(message.get("method", ""))
        self.state.apply_notification(method, message.get("params", {}))
        self._render_all()
        if method == "turn/completed":
            self._load_remote_status()
            self._send_next_queued_input()
        self._refresh_status()

    def _display_items(self) -> list[ViewItem]:
        items = self.state.visible_items(raw=self.raw_mode)
        if self.raw_mode:
            return items
        display: list[ViewItem] = []
        index = 0
        while index < len(items):
            item = items[index]
            exploratory = (
                item.type == "tool"
                and item.name in {"read_file", "list_files", "search_files", "view_image"}
                and not item.isError
                and item.status not in {"failed", "rejected", "interrupted", "cancelled"}
            )
            if not exploratory:
                display.append(items[index])
                index += 1
                continue
            end = index + 1
            while (
                end < len(items)
                and items[end].type == "tool"
                and items[end].name in {"read_file", "list_files", "search_files", "view_image"}
                and not items[end].isError
                and items[end].status not in {"failed", "rejected", "interrupted", "cancelled"}
            ):
                end += 1
            tools = items[index:end]
            if len(tools) == 1:
                display.append(tools[0])
            else:
                running = any(tool.status in {"in_progress", "running", "started"} for tool in tools)
                exploration = _exploration_summary(tools)
                display.append(
                    ViewItem(
                        id=f"tool-group:{tools[0].id}",
                        type="tool",
                        status="running" if running else "completed",
                        output=exploration,
                        name="Exploring" if running else "Explored",
                        metadata={"itemIds": [tool.id for tool in tools]},
                    )
                )
            index = end
        return display

    def _render_all(self) -> None:
        transcript = self.query_one("#transcript", VerticalScroll)
        items = self._display_items()
        desired = {item.id for item in items}
        for item_id in set(self._item_widgets) - desired:
            self._item_widgets.pop(item_id).remove()
        active_items = [item for item in items if item.status in {"in_progress", "running", "started", "pending"}]
        history_items = [item for item in items if item not in active_items]
        self._sync_container(transcript, history_items)
        active = self.query_one("#active-cell", Vertical)
        self._sync_container(active, active_items)
        active.display = bool(active_items)
        transcript.scroll_end(animate=False)

    def _sync_container(self, container: Vertical | VerticalScroll, items: list[ViewItem]) -> None:
        for index, item in enumerate(items):
            cell_type = _cell_type(item)
            if widget := self._item_widgets.get(item.id):
                if widget.parent is not container or type(widget) is not cell_type:
                    widget.remove()
                    widget = cell_type(item, raw=self.raw_mode)
                    self._item_widgets[item.id] = widget
                else:
                    widget.raw = self.raw_mode
                    widget.set_item(item)
                    continue
            else:
                widget = cell_type(item, raw=self.raw_mode)
                self._item_widgets[item.id] = widget
            next_widget = next(
                (
                    self._item_widgets[next_item.id]
                    for next_item in items[index + 1 :]
                    if next_item.id in self._item_widgets and self._item_widgets[next_item.id].parent is container
                ),
                None,
            )
            container.mount(widget, before=next_widget)

    def _render_item(self, item: ViewItem) -> None:
        if not self.state.item_visible(item, raw=self.raw_mode):
            if widget := self._item_widgets.pop(item.id, None):
                widget.remove()
            return
        if widget := self._item_widgets.get(item.id):
            if type(widget) is _cell_type(item):
                widget.set_item(item)
            else:
                widget.remove()
                widget = _cell_type(item)(item, raw=self.raw_mode)
                self._item_widgets[item.id] = widget
                self.query_one("#transcript", VerticalScroll).mount(widget)
        else:
            widget = _cell_type(item)(item, raw=self.raw_mode)
            self._item_widgets[item.id] = widget
            self.query_one("#transcript", VerticalScroll).mount(widget)
        self.query_one("#transcript", VerticalScroll).scroll_end(animate=False)

    def _refresh_status(self) -> None:
        thread = self.state.thread
        usage = self.state.usage
        state = (
            self.state.connection_state
            if self.state.connection_state != "connected"
            else "waiting approval"
            if self.state.pending_approval
            else "starting"
            if self.thread_id in self._pending_turn_starts
            else thread.get("status", "idle")
        )
        queued = len(self._queued_inputs.get(self.thread_id, ()))
        running_turn = next(
            (turn for turn in reversed(list(self.state.turns.values())) if turn.get("status") == "running"),
            None,
        )
        if state == "running":
            elapsed = _format_elapsed(
                max(0, int(time.time() - float((running_turn or {}).get("started_at", time.time()))))
            )
            state = f"Working ({elapsed} · Esc to interrupt)"
        elif state == "waiting approval":
            state = "Waiting for approval"
        elif state == "starting":
            state = "Starting turn"
        tokens = usage.get("total_tokens") or usage.get("input_tokens", 0) + usage.get("output_tokens", 0)
        calls = thread.get("model_calls", {})
        call_status = f" · calls {calls.get('turn', 0)}/{calls.get('rejected', 0)} rejected" if calls else ""
        requests = self._activity.get("modelRequests", {})
        protocol = self._activity.get("protocol", {})
        tools = self._activity.get("tools", {})
        if requests or protocol or tools:
            call_status = (
                f" | requests {requests.get('succeeded', 0)}/{requests.get('started', 0)}"
                f" failed {requests.get('failed', 0)}"
                f" | protocol rejected {protocol.get('rejected', 0)}"
                f" | tools {tools.get('succeeded', 0)}/{tools.get('started', 0)} failed {tools.get('failed', 0)}"
            )
        active = next(
            (
                item
                for item in reversed(self.state.visible_items(raw=self.raw_mode))
                if item.status in {"in_progress", "running", "started", "pending"}
            ),
            None,
        )
        detail = (
            _tool_input(active)
            if active and active.type == "tool"
            else (active.summary or active.content)
            if active
            else ""
        )
        detail_line = f"\n  └ {detail[:240]}" if detail else ""
        self.query_one("#status", Static).update(
            f"{state} · {thread.get('permission_profile', 'workspace-write')} · "
            f"{thread.get('model') or 'default'} · tokens {tokens}"
            f"{' · queued ' + str(queued) if queued else ''}{call_status} · {thread.get('id', self.thread_id)}"
            f"{detail_line}"
        )
        self.query_one("#approval-actions", Horizontal).display = self.state.pending_approval is not None

    @work(thread=True)
    def _load_remote_status(self) -> None:
        thread_id = self.thread_id
        try:
            result = self.rpc.call("thread/status", threadId=thread_id)
            self.call_from_thread(self._set_activity, thread_id, result)
        except Exception:
            return

    def _set_activity(self, thread_id: str, result: dict[str, Any]) -> None:
        if thread_id != self.thread_id:
            return
        self._activity = dict(result.get("activity", {}))
        self.state.usage = dict(result.get("usage", self.state.usage))
        self._refresh_status()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "send":
            self.action_submit()
        elif event.button.id == "review-approval" and self.state.pending_approval:
            self.push_screen(ApprovalScreen(self.state.pending_approval), self._approval_decided)

    def _approval_decided(self, result: str | None) -> None:
        if result is None:
            return
        approval = self.state.pending_approval
        if approval and (request_id := approval.get("serverRequestId")):
            self.rpc.respond(request_id, {"decision": result})
            self._finish_approval(result)
        elif result in {"accept", "acceptForSession"}:
            self._command("/approve thread" if result == "acceptForSession" else "/approve once")
        else:
            self._command("/reject")
        if result == "cancel":
            self.query_one("#composer", TextArea).focus()

    def _finish_approval(self, decision: str) -> None:
        if not self.state.pending_approval:
            return
        approval_id = str(self.state.pending_approval["id"])
        status = "approve" if decision in {"accept", "acceptForSession", "approve"} else "reject"
        self.state.resolve_approval(approval_id, status)
        self._render_all()
        self._refresh_status()

    def on_composer_submitted(self, event: Composer.Submitted) -> None:
        self.action_submit()

    def on_composer_history(self, event: Composer.History) -> None:
        if not self._prompt_history:
            return
        composer = self.query_one("#composer", TextArea)
        if event.direction < 0:
            if self._history_index is None:
                self._history_draft = self._current_submission()
                self._history_index = len(self._prompt_history) - 1
            else:
                self._history_index = max(0, self._history_index - 1)
            self._restore_submission(self._prompt_history[self._history_index])
        elif self._history_index is not None:
            self._history_index += 1
            if self._history_index < len(self._prompt_history):
                self._restore_submission(self._prompt_history[self._history_index])
            else:
                self._restore_submission(self._history_draft)
                self._history_index = None
                self._history_draft = ComposerSubmission("")
        composer.move_cursor(composer.document.end)

    def on_text_area_changed(self, event: TextArea.Changed) -> None:
        if event.text_area.id != "composer":
            return
        text = event.text_area.text.strip()
        hint = self.query_one("#command-hint", Static)
        if text:
            self._backtrack_primed = False
            self._backtrack_thread_id = ""
            self._quit_primed = False
        if not text.startswith("/"):
            hint.display = False
            return
        token = text.partition(" ")[0]
        matches = [spec for spec in COMMAND_SPECS if spec.name.startswith(token) and spec.maturity != "unavailable"][:6]
        hint.update("  ·  ".join(f"{spec.name}{' ' + spec.argument if spec.argument else ''}" for spec in matches))
        hint.display = bool(matches)

    def _current_submission(self) -> ComposerSubmission:
        text = self.query_one("#composer", TextArea).text.strip()
        return ComposerSubmission(text, tuple(image for image in self._draft_images if image.placeholder in text))

    def _restore_submission(self, submission: ComposerSubmission) -> None:
        self._draft_images = list(submission.images)
        self.query_one("#composer", TextArea).text = submission.text

    def _save_current_draft(self) -> None:
        if self.thread_id and self.is_mounted:
            self._drafts[self.thread_id] = self._current_submission()

    def action_paste_image(self) -> None:
        self._paste_image()

    @work(thread=True)
    def _paste_image(self) -> None:
        try:
            path = paste_image_to_temp_png()
            self.call_from_thread(self._attach_image, path)
        except Exception as error:
            self.call_from_thread(self._write_notice, "error", f"Failed to paste image: {error}")

    def _attach_image(self, path: Path) -> None:
        composer = self.query_one("#composer", TextArea)
        placeholder = f"[Image #{len(self._draft_images) + 1}]"
        composer.insert((" " if composer.text and not composer.text[-1].isspace() else "") + placeholder)
        self._draft_images.append(LocalImageAttachment(path, placeholder))
        composer.focus()

    def action_submit(self) -> None:
        composer = self.query_one("#composer", TextArea)
        submission = self._current_submission()
        text = submission.text
        composer.text = ""
        self._draft_images = []
        if not submission.user_input():
            return
        if not submission.images and text.startswith("!"):
            command = text[1:].strip()
            if not command:
                self._write_notice("error", "Shell command must not be empty")
                return
            if not self._prompt_history or self._prompt_history[-1] != submission:
                self._prompt_history.append(submission)
            self._history_index = None
            self._history_draft = ComposerSubmission("")
            self._run_shell(command)
        elif not submission.images and text.startswith("/"):
            self._command(text)
        else:
            if not self._prompt_history or self._prompt_history[-1] != submission:
                self._prompt_history.append(submission)
            self._history_index = None
            self._history_draft = ComposerSubmission("")
            if self.state.thread.get("status") == "running" or self.thread_id in self._pending_turn_starts:
                self._queued_inputs.setdefault(self.thread_id, deque()).append(submission)
                self._refresh_pending_inputs()
                self._send_next_queued_input(self.thread_id)
            else:
                self._pending_turn_starts.add(self.thread_id)
                self._refresh_status()
                self._start_turn(self.thread_id, submission, False)

    def _refresh_pending_inputs(self) -> None:
        if not self.is_mounted:
            return
        queued = self._queued_inputs.get(self.thread_id, deque())
        preview = self.query_one("#pending-inputs", Static)
        preview.update(
            "queued follow-ups (Alt+Up to edit)\n"
            + "\n".join(
                f"  {index}. {submission.text.replace(chr(10), ' ')[:160]}"
                for index, submission in enumerate(queued, 1)
            )
        )
        preview.display = bool(queued)
        self._refresh_status()

    def action_edit_queued(self) -> None:
        composer = self.query_one("#composer", TextArea)
        queued = self._queued_inputs.get(self.thread_id)
        if composer.text or not queued:
            return
        self._restore_submission(queued.pop())
        self._refresh_pending_inputs()
        composer.focus()

    def _send_next_queued_input(self, thread_id: str | None = None) -> None:
        thread_id = thread_id or self.thread_id
        if thread_id != self.thread_id:
            return
        queued = self._queued_inputs.get(thread_id)
        if thread_id in self._pending_turn_starts or not queued:
            return
        submission = queued.popleft()
        self._pending_turn_starts.add(thread_id)
        self._refresh_pending_inputs()
        if self.state.thread.get("status") == "running":
            turn = next(
                (item for item in reversed(list(self.state.turns.values())) if item.get("status") == "running"),
                None,
            )
            if turn:
                self._steer_turn(thread_id, turn["id"], submission)
                return
        self._start_turn(thread_id, submission, True)

    def action_backtrack(self) -> None:
        if self.state.thread.get("status") == "running":
            self.action_interrupt()
            return
        if self.query_one("#composer", TextArea).text:
            return
        choices = [
            (
                str(item.metadata["turnId"]),
                user_input_text(item.content) if isinstance(item.content, list) else item.content or item.summary,
            )
            for item in reversed(self.state.visible_items())
            if item.type == "user_message"
            and item.metadata.get("turnId")
            and not item.metadata.get("steer")
            and self.state.turns.get(str(item.metadata["turnId"]), {}).get("status") == "completed"
        ]
        if not choices:
            self._write_notice("error", "No previous message to edit")
            return
        hint = self.query_one("#command-hint", Static)
        if not self._backtrack_primed or self._backtrack_thread_id != self.thread_id:
            self._backtrack_primed = True
            self._backtrack_thread_id = self.thread_id
            hint.update("Esc again to edit previous message")
            hint.display = True
            return
        hint.display = False
        self.push_screen(BacktrackScreen(choices), self._select_backtrack)

    def _select_backtrack(self, selection: tuple[str, str] | None) -> None:
        self._backtrack_primed = False
        if selection:
            self._fork_before_turn(*selection)

    @work(thread=True)
    def _fork_before_turn(self, turn_id: str, prompt: str) -> None:
        try:
            thread = self.rpc.call("thread/fork", threadId=self.thread_id, beforeTurnId=turn_id)["thread"]
            self._target_thread_id = thread["id"]
            self._hydrating = True
            snapshot = self.rpc.call("thread/resume", threadId=thread["id"])
            self.call_from_thread(self._finish_backtrack, thread["id"], snapshot, prompt)
        except Exception as error:
            self.call_from_thread(self._command_error, error)

    def _finish_backtrack(self, thread_id: str, snapshot: dict[str, Any], prompt: str) -> None:
        self._finish_hydrate(thread_id, snapshot)
        composer = self.query_one("#composer", TextArea)
        composer.text = prompt
        composer.focus()

    @work(thread=True)
    def _start_turn(self, thread_id: str, submission: ComposerSubmission, queued: bool) -> None:
        try:
            turn_id = self.rpc.call(
                "turn/start",
                threadId=thread_id,
                input=submission.user_input(),
            )["turn"]["id"]
            self.call_from_thread(self._turn_started, thread_id, turn_id)
        except Exception as error:
            self.call_from_thread(self._turn_start_failed, thread_id, submission, queued, error)

    @work(thread=True)
    def _steer_turn(self, thread_id: str, turn_id: str, submission: ComposerSubmission) -> None:
        try:
            result = self.rpc.call(
                "turn/steer",
                threadId=thread_id,
                expectedTurnId=turn_id,
                input=submission.user_input(),
            )
            self.call_from_thread(self._turn_started, thread_id, result["turnId"])
        except Exception as error:
            self.call_from_thread(self._turn_start_failed, thread_id, submission, True, error)

    @work(thread=True)
    def _run_shell(self, command: str) -> None:
        try:
            session = self.rpc.call(
                "command/exec", threadId=self.thread_id, command=command, pty=False
            )["session"]
            while session["running"]:
                time.sleep(0.05)
                session = self.rpc.call("command/read", sessionId=session["id"])["session"]
        except Exception as error:
            self.call_from_thread(self._command_error, error)

    def _turn_started(self, thread_id: str, turn_id: str) -> None:
        self._pending_turn_starts.discard(thread_id)
        self._turn_ids[thread_id] = turn_id
        if thread_id != self.thread_id:
            return
        self.turn_id = turn_id
        self._send_next_queued_input(thread_id)
        self._refresh_status()

    def _turn_start_failed(
        self, thread_id: str, submission: ComposerSubmission, queued: bool, error: Exception
    ) -> None:
        self._pending_turn_starts.discard(thread_id)
        if queued:
            self._queued_inputs.setdefault(thread_id, deque()).appendleft(submission)
        elif thread_id == self.thread_id:
            composer = self.query_one("#composer", TextArea)
            if not composer.text:
                self._restore_submission(submission)
        if thread_id == self.thread_id:
            self._refresh_pending_inputs()
            self._write_notice("error", str(error))

    def action_threads(self) -> None:
        self._load_threads("")

    @work(thread=True)
    def _load_threads(self, search: str) -> None:
        try:
            active = self.rpc.call("thread/list", archived=False)["data"]
            archived = self.rpc.call("thread/list", archived=True)["data"]
            self.call_from_thread(self._show_threads, active, archived, search)
        except Exception as error:
            self.call_from_thread(self._command_error, error)

    def _show_threads(
        self, active: list[dict[str, Any]], archived: list[dict[str, Any]], search: str
    ) -> None:
        self.push_screen(
            ThreadPickerScreen(active, archived, self.thread_id, search),
            self._thread_selected,
        )

    def _thread_selected(self, choice: ThreadChoice | None) -> None:
        if not choice:
            return
        thread_id = str(choice.thread["id"])
        if choice.archived:
            name = choice.thread.get("name") or choice.thread.get("preview") or thread_id[:12]
            self.push_screen(
                ConfirmScreen(f"Unarchive and open {name}?"),
                lambda confirmed: self._begin_thread_switch(thread_id, unarchive=True) if confirmed else None,
            )
            return
        self._begin_thread_switch(thread_id)

    def _begin_thread_switch(self, thread_id: str, *, unarchive: bool = False) -> None:
        self._save_current_draft()
        self._target_thread_id = thread_id
        self._hydrating = True
        self._resume_thread(thread_id, unarchive)

    @work(thread=True)
    def _resume_thread(self, thread_id: str, unarchive: bool) -> None:
        try:
            if unarchive:
                self.rpc.call("thread/unarchive", threadId=thread_id)
            snapshot = self.rpc.call("thread/resume", threadId=thread_id)
            self.call_from_thread(self._finish_hydrate, thread_id, snapshot)
        except Exception as error:
            self.call_from_thread(self._command_error, error)

    def _command(self, text: str) -> None:
        command, _, argument = text.partition(" ")
        try:
            spec = resolve_command(command)
        except ValueError as error:
            self._write_notice("error", str(error))
            return
        command = spec.name
        if spec.handler == "unavailable":
            self._write_notice("error", f"{command} is unavailable")
        elif command == "/exit":
            self.exit()
        elif command == "/help":
            self._show_help()
        elif command == "/raw":
            self.action_toggle_raw()
        elif command == "/copy":
            self._copy_last_message()
        elif command == "/threads" or command == "/resume" and not argument:
            self._load_threads(argument)
        elif command == "/resume":
            self._begin_thread_switch(argument)
        elif command in {"/fork", "/new"}:
            self._save_current_draft()
            self._command_rpc(command, argument)
        elif command == "/permissions" and argument == "danger-full-access":
            self.push_screen(
                ConfirmScreen("danger-full-access disables OS filesystem isolation. Continue?"),
                lambda confirmed: self._command_rpc(command, argument, confirmed=confirmed) if confirmed else None,
            )
        else:
            self._command_rpc(command, argument)

    @work(thread=True)
    def _command_rpc(self, command: str, argument: str, *, confirmed: bool = False) -> None:
        try:
            result: Any = None
            action = "notice"
            if command == "/status":
                result, action = self.rpc.call("thread/status", threadId=self.thread_id), "status"
            elif command == "/model":
                result = self.rpc.call("thread/model/set", threadId=self.thread_id, model=argument)
            elif command == "/permissions":
                result = self.rpc.call(
                    "thread/permissions/set",
                    threadId=self.thread_id,
                    permissionProfile=argument,
                    confirmed=confirmed,
                )
            elif command == "/compact":
                result = self.rpc.call("thread/compact/start", threadId=self.thread_id)
            elif command == "/resume":
                self._target_thread_id = argument
                self._hydrating = True
                result, action = self.rpc.call("thread/resume", threadId=argument), "switch"
            elif command == "/fork":
                thread = self.rpc.call("thread/fork", threadId=self.thread_id)["thread"]
                self._target_thread_id = thread["id"]
                self._hydrating = True
                result, action = self.rpc.call("thread/resume", threadId=thread["id"]), "switch"
            elif command == "/new":
                thread = self.rpc.call("thread/start", cwd=str(self.cwd))["thread"]
                self._target_thread_id = thread["id"]
                self._hydrating = True
                result, action = self.rpc.call("thread/resume", threadId=thread["id"]), "switch"
            elif command == "/goal":
                result = self.rpc.call("thread/goal/set", threadId=self.thread_id, goal=argument)
            elif command == "/rename":
                result = self.rpc.call("thread/name/set", threadId=self.thread_id, name=argument)
            elif command == "/archive":
                result = self.rpc.call("thread/archive", threadId=self.thread_id)
            elif command == "/skills":
                result, action = self.rpc.call("skills/list", cwd=str(self.cwd)), "detail"
            elif command == "/plugins":
                result, action = self.rpc.call("plugin/list"), "detail"
            elif command == "/mcp":
                result, action = self.rpc.call("mcpServerStatus/list"), "detail"
            elif command == "/diff":
                result, action = self.rpc.call("git/diff", threadId=self.thread_id), "diff"
            elif command == "/review":
                target = (
                    {"type": "custom", "instructions": argument}
                    if argument
                    else {"type": "uncommittedChanges"}
                )
                result = self.rpc.call("review/start", threadId=self.thread_id, target=target)
            elif command == "/agent":
                result, action = self.rpc.call("agent/list", threadId=self.thread_id), "detail"
            elif command == "/ps":
                result, action = self.rpc.call("command/list"), "terminals"
            elif command == "/stop":
                result = self.rpc.call("command/terminate", sessionId=argument)
            elif command == "/interrupt":
                turn = next(
                    (
                        item
                        for item in reversed(list(self.state.turns.values()))
                        if item.get("status") == "running"
                    ),
                    None,
                )
                if not turn:
                    raise RuntimeError("Thread has no active turn")
                result = self.rpc.call(
                    "turn/interrupt", threadId=self.thread_id, turnId=turn["id"]
                )
            elif command in {"/approve", "/reject"}:
                if not self.state.pending_approval:
                    raise RuntimeError("No approval is pending")
                approval = self.state.pending_approval
                scope = argument or "once" if command == "/approve" else "once"
                if request_id := approval.get("serverRequestId"):
                    decision = (
                        "acceptForSession"
                        if command == "/approve" and scope == "thread"
                        else "accept"
                        if command == "/approve"
                        else "decline"
                    )
                    self.rpc.respond(
                        request_id,
                        {"decision": decision},
                    )
                    result, action = {"decision": decision}, "approval"
                else:
                    result = self.rpc.call(
                        "approval/resolve",
                        threadId=self.thread_id,
                        requestId=approval["id"],
                        decision="approve" if command == "/approve" else "reject",
                        scope=scope,
                        comment=argument if command == "/reject" else "",
                    )
                    action = "approval"
            elif command in {"/plan", "/work"}:
                result = self.rpc.call("client/command", threadId=self.thread_id, command=command, argument=argument)
            else:
                raise RuntimeError(f"No TUI handler for {command}")
            self.call_from_thread(self._command_result, command, action, result)
        except Exception as error:
            self.call_from_thread(self._command_error, error)

    @staticmethod
    def _status_body(result: dict[str, Any]) -> str:
        thread = result.get("thread", {})
        model = result.get("model", {})
        response = model.get("response", {})
        calls = result.get("calls", {})
        activity = result.get("activity", {})
        sandbox = result.get("sandbox", {})
        git = result.get("git", {})
        thread_status = thread.get("status", "-")
        if isinstance(thread_status, dict):
            thread_status = thread_status.get("type", "-")

        def compact(value: Any) -> str:
            if value in (None, "", {}, []):
                return "-"
            return json.dumps(value, ensure_ascii=False, separators=(",", ":"))

        return "\n".join(
            [
                "THREAD",
                f"id: {thread.get('id', '-')}",
                f"status: {thread_status}  mode: {result.get('mode', '-')}  maturity: {result.get('maturity', '-')}",
                f"cwd: {thread.get('cwd', '-')}",
                f"git branch: {git.get('branch') or '-'}",
                f"permission: {result.get('permissionProfile') or thread.get('permission_profile', '-')}",
                "",
                "MODEL",
                f"configured: {model.get('configured') or '-'}",
                f"resolved: {model.get('resolved') or '-'}",
                f"provider: {model.get('provider') or '-'}",
                f"state: {model.get('stateMode') or '-'}  cost tracking: {model.get('costTracking') or '-'}",
                f"streaming: {model.get('streaming')}",
                f"request options: {compact(model.get('requestOptions'))}",
                f"capabilities: {compact(model.get('capabilities'))}",
                "",
                "MODEL CALLS",
                f"this turn: {calls.get('turn', 0)}  accepted: {calls.get('accepted', 0)}  rejected: {calls.get('rejected', 0)}  in flight: {calls.get('inFlight', 0)}",
                f"thread total: {calls.get('thread', 0)}",
                f"requests: {compact(activity.get('modelRequests'))}",
                f"protocol: {compact(activity.get('protocol'))}",
                f"tools: {compact(activity.get('tools'))}",
                f"approvals: {compact(activity.get('approvals'))}",
                "",
                "LAST RESPONSE",
                f"id: {response.get('id') or '-'}  status: {response.get('status') or '-'}",
                f"created: {response.get('createdAt') or '-'}  completed: {response.get('completedAt') or '-'}",
                f"service tier: {response.get('serviceTier') or '-'}  background: {response.get('background')}",
                f"reasoning: {compact(response.get('reasoning'))}",
                f"text: {compact(response.get('text'))}",
                f"parallel tool calls: {response.get('parallelToolCalls')}  store: {response.get('store')}",
                f"limits: max_output_tokens={response.get('maxOutputTokens')} temperature={response.get('temperature')} top_p={response.get('topP')} truncation={response.get('truncation')}",
                f"incomplete: {compact(response.get('incompleteDetails'))}  error: {compact(response.get('error'))}",
                f"response usage: {compact(response.get('usage'))}",
                "",
                "THREAD USAGE",
                compact(result.get("usage")),
                "",
                "SANDBOX",
                f"mode: {sandbox.get('sandboxMode') or thread.get('permission_profile', '-')}",
                f"backend: {sandbox.get('sandboxBackend') or '-'}  degraded: {sandbox.get('sandboxDegraded')}",
                f"network: {sandbox.get('networkAccess')}  writable roots: {compact(sandbox.get('writableRoots'))}",
            ]
        )

    def _command_result(self, command: str, action: str, result: Any) -> None:
        if action == "switch":
            self._finish_hydrate(result["thread"]["id"], result)
        elif action == "status":
            self.state.thread = dict(result["thread"])
            self.state.usage = dict(result.get("usage", {}))
            self.state.thread["model"] = result.get("model", {}).get("resolved") or self.state.thread.get("model", "")
            self.state.thread["model_calls"] = dict(result.get("calls", {}))
            self._activity = dict(result.get("activity", {}))
            self._refresh_status()
            self.push_screen(DetailScreen("Thread status", self._status_body(result)))
        elif action == "diff":
            self.push_screen(DetailScreen("Working tree diff", result.get("patch") or "No changes"))
        elif action == "terminals":
            self.state.background_terminals = list(result.get("data", []))
            self.push_screen(DetailScreen("Background terminals", json.dumps(result, ensure_ascii=False, indent=2)))
        elif action == "detail":
            self.push_screen(DetailScreen(command, json.dumps(result, ensure_ascii=False, indent=2)))
        elif action == "approval":
            self._finish_approval(str(result["decision"]))
        else:
            self._write_notice("client_command", f"{command} completed")

    def _show_help(self) -> None:
        lines = []
        for spec in COMMAND_SPECS:
            alias = f" ({', '.join(spec.aliases)})" if spec.aliases else ""
            argument = f" {spec.argument}" if spec.argument else ""
            lines.append(f"{spec.name}{argument}{alias} [{spec.maturity}] — {spec.description}")
        self.push_screen(DetailScreen("HekGemi commands", "\n".join(lines)))

    def _copy_last_message(self) -> None:
        item = next(
            (item for item in reversed(self.state.visible_items(raw=False)) if item.type in {"assistant_message", "plan"}),
            None,
        )
        if not item:
            self._write_notice("error", "No assistant message is available")
            return
        self.copy_to_clipboard(item.content or item.summary)
        self._write_notice("client_command", "Copied the latest assistant message")

    def action_toggle_raw(self) -> None:
        self.raw_mode = not self.raw_mode
        self._render_all()
        self._write_notice("client_command", f"Expanded transcript {'on' if self.raw_mode else 'off'}")

    def _write_notice(self, item_type: str, content: str) -> None:
        self._render_item(
            ViewItem(f"local:{uuid4().hex}", "notice" if item_type == "client_command" else item_type, content=content)
        )

    def action_interrupt(self) -> None:
        if self.state.thread.get("status") == "running":
            self._quit_primed = False
            self._command("/interrupt")
            return
        composer = self.query_one("#composer", TextArea)
        if composer.text:
            composer.text = ""
        hint = self.query_one("#command-hint", Static)
        if self._quit_primed:
            self.exit()
        else:
            self._quit_primed = True
            hint.update("Ctrl+C again to quit")
            hint.display = True
