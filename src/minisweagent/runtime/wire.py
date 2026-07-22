"""Translate persisted Core events into Codex-style App Server notifications."""

from dataclasses import asdict, is_dataclass
from importlib.metadata import PackageNotFoundError, version
from typing import Any

from minisweagent.runtime.store import ThreadStore
from minisweagent.runtime.types import Event, Thread, Turn


def _data(value: Thread | Turn | dict[str, Any]) -> dict[str, Any]:
    if isinstance(value, dict):
        return dict(value)
    if hasattr(value, "to_dict"):
        return value.to_dict()
    if is_dataclass(value):
        return asdict(value)
    raise TypeError(type(value).__name__)


def _version() -> str:
    try:
        return version("mini-swe-agent")
    except PackageNotFoundError:
        return "0.0.0"


def thread_to_codex(
    value: Thread | dict[str, Any], *, turns: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    thread = _data(value)
    git = thread.get("git_info") or {}
    status = thread.get("status", "idle")
    return {
        "id": str(thread["id"]),
        "sessionId": str(thread.get("parent_thread_id") or thread["id"]),
        "forkedFromId": thread.get("forked_from_id"),
        "parentThreadId": thread.get("parent_thread_id"),
        "preview": str(thread.get("goal") or thread.get("name") or ""),
        "ephemeral": False,
        "modelProvider": "openai",
        "createdAt": float(thread.get("created_at", 0)),
        "updatedAt": float(thread.get("updated_at", 0)),
        "recencyAt": float(thread.get("updated_at", 0)),
        "status": {"type": "active", "activeFlags": []} if status == "running" else {"type": "idle"},
        "path": None,
        "cwd": str(thread.get("cwd", "")),
        "cliVersion": _version(),
        "source": "appServer",
        "threadSource": None,
        "agentNickname": None,
        "agentRole": git.get("role"),
        "gitInfo": {
            "sha": git.get("sha"),
            "branch": git.get("branch"),
            "originUrl": git.get("originUrl") or git.get("origin_url"),
        }
        if git
        else None,
        "name": thread.get("name") or None,
        "turns": turns or [],
    }


def turn_to_codex(
    value: Turn | dict[str, Any], *, items: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    turn = _data(value)
    raw_status = str(turn.get("status", "running"))
    status = {
        "running": "inProgress",
        "limited": "failed",
    }.get(raw_status, raw_status)
    started_at = turn.get("started_at")
    completed_at = turn.get("ended_at")
    error = str(turn.get("error") or "")
    return {
        "id": str(turn["id"]),
        "items": items or [],
        "itemsView": "full" if items is not None else "notLoaded",
        "status": status,
        "error": {"message": error, "codexErrorInfo": None, "additionalDetails": None}
        if status == "failed" and error
        else None,
        "startedAt": float(started_at) if started_at is not None else None,
        "completedAt": float(completed_at) if completed_at is not None else None,
        "durationMs": round((float(completed_at) - float(started_at)) * 1000)
        if started_at is not None and completed_at is not None
        else None,
    }


def _status(value: str) -> str:
    return {
        "running": "inProgress",
        "in_progress": "inProgress",
        "pending": "inProgress",
        "rejected": "declined",
        "interrupted": "failed",
    }.get(value, value if value in {"completed", "failed", "declined"} else "completed")


def _patch_changes(patch: str) -> list[dict[str, Any]]:
    headers = {
        "*** Add File: ": "add",
        "*** Delete File: ": "delete",
        "*** Update File: ": "update",
    }
    changes: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    lines: list[str] = []
    for line in patch.splitlines():
        match = next(((prefix, kind) for prefix, kind in headers.items() if line.startswith(prefix)), None)
        if match:
            if current:
                current["diff"] = "\n".join(lines)
                changes.append(current)
            prefix, kind = match
            change_kind = {"type": kind}
            if kind == "update":
                change_kind["move_path"] = None
            current = {"path": line.removeprefix(prefix), "kind": change_kind, "diff": ""}
            lines = [line]
        elif current and line.startswith("*** Move to: "):
            current["kind"]["move_path"] = line.removeprefix("*** Move to: ")
            lines.append(line)
        elif current and not line.startswith("*** End Patch"):
            lines.append(line)
    if current:
        current["diff"] = "\n".join(lines)
        changes.append(current)
    return changes


def item_to_codex(
    item: dict[str, Any], *, cwd: str = "", tool_start: dict[str, Any] | None = None
) -> dict[str, Any] | None:
    item_type = str(item.get("type", ""))
    item_id = str(item.get("id", ""))
    if item_type == "user_message":
        return {
            "type": "userMessage",
            "id": item_id,
            "clientId": item.get("clientId", item.get("metadata", {}).get("clientId")),
            "content": item.get("content", []),
        }
    if item_type == "assistant_message":
        text = str(item.get("content") or item.get("summary") or "")
        return {"type": "agentMessage", "id": item_id, "text": text, "phase": None, "memoryCitation": None}
    if item_type == "review_finding":
        metadata = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
        return {
            "type": "reviewFinding",
            "id": item_id,
            "title": str(item.get("title") or metadata.get("title") or ""),
            "body": str(item.get("body") or item.get("content") or metadata.get("body") or ""),
            "file": str(item.get("file") or metadata.get("file") or ""),
            "start": item.get("start", metadata.get("start")),
            "end": item.get("end", metadata.get("end")),
            "priority": int(item.get("priority", metadata.get("priority", 2))),
        }
    if item_type == "reasoning":
        return {
            "type": "reasoning",
            "id": item_id,
            "summary": [str(item["summary"])] if item.get("summary") else [],
            "content": [str(item["content"])] if item.get("content") else [],
        }
    if item_type == "compaction":
        return {"type": "contextCompaction", "id": item_id}
    if item_type not in {"tool", "user_shell"}:
        return None
    source = tool_start or item
    name = str(source.get("name") or item.get("name") or "")
    arguments = source.get("arguments") if isinstance(source.get("arguments"), dict) else {}
    status = _status(str(item.get("status") or source.get("status") or "completed"))
    if name == "apply_patch":
        return {
            "type": "fileChange",
            "id": item_id,
            "changes": source.get("changes") or _patch_changes(str(arguments.get("patch", ""))),
            "status": status,
        }
    metadata = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
    command = str(arguments.get("command") or source.get("inputPreview") or item.get("content") or name)
    if command.startswith("$ "):
        command = command[2:]
    return {
        "type": "commandExecution",
        "id": item_id,
        "command": command,
        "cwd": cwd,
        "processId": str(metadata.get("sessionId")) if metadata.get("sessionId") else None,
        "source": "userShell" if item_type == "user_shell" else "agent",
        "status": status,
        "commandActions": [],
        "aggregatedOutput": str(item.get("output")) if item.get("output") is not None else None,
        "exitCode": metadata.get("returncode")
        if metadata.get("returncode") is not None
        else (None if status == "inProgress" else int(bool(item.get("isError")))),
        "durationMs": metadata.get("durationMs"),
    }


def _notification(method: str, **params: Any) -> dict[str, Any]:
    return {"method": method, "params": params}


def _tool_start(store: ThreadStore, event: Event) -> dict[str, Any]:
    call_id = str(event.data.get("callId", ""))
    for candidate in reversed(store.events(event.thread_id, turn_id=event.turn_id)):
        if candidate.seq >= event.seq:
            continue
        if candidate.type == "item/tool_started" and candidate.data.get("callId") == call_id:
            return candidate.data
    return {}


def event_to_notifications(event: Event, store: ThreadStore) -> list[dict[str, Any]]:
    event_type = event.type
    data = event.data
    thread_id = event.thread_id
    turn_id = event.turn_id or ""
    timestamp_ms = round(event.timestamp * 1000)
    if event_type == "thread/started":
        return [_notification("thread/started", thread=thread_to_codex(data.get("thread", data)))]
    if event_type == "thread/name/updated":
        return [_notification(event_type, threadId=thread_id, threadName=data.get("name"))]
    if event_type == "thread/goal/updated":
        thread = store.get_thread(thread_id)
        return [
            _notification(
                event_type,
                threadId=thread_id,
                turnId=event.turn_id,
                goal={
                    "threadId": thread_id,
                    "objective": str(data.get("goal", "")),
                    "status": "active",
                    "tokenBudget": None,
                    "tokensUsed": 0,
                    "timeUsedSeconds": 0,
                    "createdAt": thread.created_at,
                    "updatedAt": event.timestamp,
                },
            )
        ]
    if event_type == "thread/goal/cleared":
        return [_notification(event_type, threadId=thread_id)]
    if event_type in {"thread/model/updated", "thread/permissions/updated"}:
        return [_notification(event_type, threadId=thread_id, **data)]
    if event_type in {"thread/archived", "thread/unarchived"}:
        return [_notification(event_type, threadId=thread_id)]
    if event_type == "turn/started":
        return [_notification(event_type, threadId=thread_id, turn=turn_to_codex(data["turn"]))]
    if event_type in {"turn/completed", "turn/failed", "turn/interrupted", "turn/limited"}:
        turn = turn_to_codex(store.get_turn(turn_id))
        notifications = []
        if turn["status"] == "failed" and turn["error"]:
            notifications.append(
                _notification("error", error=turn["error"], willRetry=False, threadId=thread_id, turnId=turn_id)
            )
        notifications.append(_notification("turn/completed", threadId=thread_id, turn=turn))
        return notifications
    if event_type == "item/delta":
        common = {
            "threadId": thread_id,
            "turnId": turn_id,
            "itemId": str(data["itemId"]),
            "delta": str(data.get("delta", "")),
        }
        item_type = data.get("type")
        field = data.get("field")
        if item_type == "assistant_message":
            return [_notification("item/agentMessage/delta", **common)]
        if item_type == "reasoning" and field == "summary":
            return [_notification("item/reasoning/summaryTextDelta", **common, summaryIndex=0)]
        if item_type == "reasoning":
            return [_notification("item/reasoning/textDelta", **common, contentIndex=0)]
        if item_type == "user_shell":
            return [_notification("item/commandExecution/outputDelta", **common)]
        return []
    if event_type in {"item/created", "item/started", "item/completed"}:
        item = dict(data.get("item", data))
        if item.get("type") in {"tool", "error"}:
            if item.get("type") == "error" and turn_id:
                error = {"message": str(item.get("content", "")), "codexErrorInfo": None, "additionalDetails": None}
                return [_notification("error", error=error, willRetry=False, threadId=thread_id, turnId=turn_id)]
            return []
        wire_item = item_to_codex(item, cwd=store.get_thread(thread_id).cwd)
        if wire_item is None:
            return []
        if event_type == "item/created":
            return [
                _notification("item/started", item=wire_item, threadId=thread_id, turnId=turn_id, startedAtMs=timestamp_ms),
                _notification("item/completed", item=wire_item, threadId=thread_id, turnId=turn_id, completedAtMs=timestamp_ms),
            ]
        method = "item/started" if event_type == "item/started" else "item/completed"
        time_key = "startedAtMs" if event_type == "item/started" else "completedAtMs"
        result = [_notification(method, item=wire_item, threadId=thread_id, turnId=turn_id, **{time_key: timestamp_ms})]
        if event_type == "item/completed" and item.get("type") == "compaction" and turn_id:
            result.append(_notification("thread/compacted", threadId=thread_id, turnId=turn_id))
        return result
    if event_type in {"item/tool_started", "item/tool_completed", "item/tool_interrupted"}:
        item = {
            "id": str(data.get("itemId") or f"tool:{data.get('callId', '')}"),
            "type": "tool",
            **data,
        }
        started = data if event_type == "item/tool_started" else _tool_start(store, event)
        if event_type == "item/tool_started":
            item["status"] = "running"
        elif event_type == "item/tool_interrupted":
            item["status"] = "interrupted"
            item["isError"] = True
        wire_item = item_to_codex(item, cwd=store.get_thread(thread_id).cwd, tool_start=started)
        if wire_item is None:
            return []
        method = "item/started" if event_type == "item/tool_started" else "item/completed"
        time_key = "startedAtMs" if event_type == "item/tool_started" else "completedAtMs"
        return [_notification(method, item=wire_item, threadId=thread_id, turnId=turn_id, **{time_key: timestamp_ms})]
    if event_type == "agent/spawned":
        return [_notification(event_type, threadId=thread_id, **data)]
    if event_type == "model/call_failed":
        details = "\n".join(
            f"{key}: {data[key]}" for key in ("reason", "head", "tail") if data.get(key)
        )
        return [
            _notification(
                "error",
                error={
                    "message": str(data.get("label") or "Model attempt rejected"),
                    "codexErrorInfo": {"attemptId": str(data.get("attemptId", ""))},
                    "additionalDetails": details or None,
                },
                willRetry=True,
                threadId=thread_id,
                turnId=turn_id,
            )
        ]
    return []
