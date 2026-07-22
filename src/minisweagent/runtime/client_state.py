"""Pure canonical event reducer shared by interactive Python clients."""

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class ViewItem:
    id: str
    type: str
    status: str = "completed"
    content: Any = ""
    summary: str = ""
    output: str = ""
    callId: str = ""
    name: str = ""
    isError: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)

    def update(self, values: dict[str, Any]) -> None:
        known = set(self.__dataclass_fields__)
        for key, value in values.items():
            if key == "metadata" and isinstance(value, dict):
                self.metadata.update(value)
            elif key in known and key != "id":
                setattr(self, key, value)
            elif key not in {"id", "type"}:
                self.metadata[key] = value

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ThreadViewState:
    thread: dict[str, Any] = field(default_factory=dict)
    turns: dict[str, dict[str, Any]] = field(default_factory=dict)
    items: dict[str, ViewItem] = field(default_factory=dict)
    item_order: list[str] = field(default_factory=list)
    pending_approval: dict[str, Any] | None = None
    background_terminals: list[dict[str, Any]] = field(default_factory=list)
    child_agents: list[dict[str, Any]] = field(default_factory=list)
    usage: dict[str, Any] = field(default_factory=dict)
    connection_state: str = "connected"
    last_seq: int = 0
    raw_events: list[dict[str, Any]] = field(default_factory=list)
    _seen_event_ids: set[str] = field(default_factory=set, repr=False)
    _pending_events: dict[int, dict[str, Any]] = field(default_factory=dict, repr=False)
    _call_items: dict[str, str] = field(default_factory=dict, repr=False)
    _approval_item_id: str = field(default="", repr=False)
    _usage_turns: set[str] = field(default_factory=set, repr=False)

    def reset(self) -> None:
        self.__dict__.update(ThreadViewState().__dict__)

    def load_resume(self, snapshot: dict[str, Any]) -> None:
        self.reset()
        self.thread = dict(snapshot.get("thread", {}))
        self.turns = {turn["id"]: dict(turn) for turn in snapshot.get("turns", [])}
        self._usage_turns = {turn["id"] for turn in snapshot.get("turns", []) if turn.get("usage")}
        self.usage = dict(snapshot.get("usage", {}))
        approvals = snapshot.get("pendingApprovals", [])
        self.pending_approval = dict(approvals[0]) if approvals else None
        for event in sorted(snapshot.get("events", []), key=lambda item: item["seq"]):
            self.apply_event(event)

    def apply_event(self, event: dict[str, Any]) -> list[ViewItem]:
        event_id = str(event.get("id") or f"{event.get('thread_id', '')}:{event.get('seq', 0)}")
        if event_id in self._seen_event_ids:
            return []
        seq = int(event.get("seq", 0))
        if seq <= self.last_seq:
            self._seen_event_ids.add(event_id)
            return []
        self._pending_events[seq] = event
        changed: list[ViewItem] = []
        while next_event := self._pending_events.pop(self.last_seq + 1, None):
            next_id = str(next_event.get("id") or f"{next_event.get('thread_id', '')}:{next_event['seq']}")
            self._seen_event_ids.add(next_id)
            self.last_seq += 1
            self.raw_events.append(next_event)
            changed.extend(self._reduce(next_event))
        return changed

    def apply_notification(self, method: str, params: dict[str, Any]) -> list[ViewItem]:
        changed: list[ViewItem] = []
        if method == "thread/started":
            self.thread = self._thread_from_notification(params["thread"])
        elif method == "thread/name/updated":
            self.thread["name"] = params.get("threadName") or ""
        elif method == "thread/goal/updated":
            self.thread["goal"] = params["goal"]["objective"]
        elif method == "thread/goal/cleared":
            self.thread["goal"] = ""
        elif method == "thread/model/updated":
            self.thread["model"] = params["model"]
        elif method == "thread/permissions/updated":
            self.thread["permission_profile"] = params["permissionProfile"]
        elif method == "thread/archived":
            self.thread["archived"] = True
        elif method == "thread/unarchived":
            self.thread["archived"] = False
        if method == "turn/started":
            turn = self._turn_from_notification(params["turn"], params["threadId"])
            self.turns[turn["id"]] = turn
            self.thread["status"] = "running"
        elif method == "turn/completed":
            turn = self._turn_from_notification(params["turn"], params["threadId"])
            self.turns[turn["id"]] = self.turns.get(turn["id"], {}) | turn
            self.thread["status"] = "idle"
        elif method == "error":
            turn_id = str(params.get("turnId", ""))
            error = params.get("error", {})
            info = error.get("codexErrorInfo") or {}
            attempt_id = str(info.get("attemptId") or len(self.items))
            content = str(error.get("message", ""))
            if error.get("additionalDetails"):
                content += f"\n{error['additionalDetails']}"
            changed.append(
                self._upsert(
                    {
                        "id": f"model-attempt:{attempt_id}" if params.get("willRetry") else f"error:{turn_id or len(self.items)}",
                        "type": "model_attempt" if params.get("willRetry") else "error",
                        "status": "rejected" if params.get("willRetry") else "completed",
                        "content": content,
                        "metadata": {"turnId": turn_id},
                    }
                )
            )
        if method in {"item/started", "item/completed"}:
            values = self._item_from_notification(params["item"])
            values["status"] = self._notification_item_status(params["item"], method)
            metadata = values.setdefault("metadata", {})
            metadata["turnId"] = params.get("turnId", "")
            time_key = "startedAtMs" if method == "item/started" else "completedAtMs"
            metadata[time_key] = params.get(time_key)
            previous = self.items.get(str(values["id"]))
            started_at = metadata.get("startedAtMs") or (previous.metadata.get("startedAtMs") if previous else None)
            if method == "item/completed" and started_at is not None and metadata[time_key] is not None:
                if metadata.get("durationMs") is None:
                    metadata["durationMs"] = metadata[time_key] - started_at
            changed.append(self._upsert(values))
        elif method in {
            "item/agentMessage/delta",
            "item/reasoning/textDelta",
            "item/reasoning/summaryTextDelta",
            "item/commandExecution/outputDelta",
        }:
            types = {
                "item/agentMessage/delta": ("assistant_message", "content"),
                "item/reasoning/textDelta": ("reasoning", "content"),
                "item/reasoning/summaryTextDelta": ("reasoning", "summary"),
                "item/commandExecution/outputDelta": ("tool", "output"),
            }
            item_type, field_name = types[method]
            item = self.items.get(str(params["itemId"])) or self._upsert(
                {"id": params["itemId"], "type": item_type, "status": "in_progress"}
            )
            setattr(item, field_name, str(getattr(item, field_name)) + str(params.get("delta", "")))
            item.metadata.setdefault("turnId", str(params.get("turnId", "")))
            changed.append(item)
        elif method in {
            "approval/required",
            "item/commandExecution/requestApproval",
            "item/fileChange/requestApproval",
        }:
            changed.extend(self.request_approval(params))
        elif method == "approval/resolved":
            changed.extend(self.resolve_approval(str(params["id"]), str(params["decision"])))
        elif method == "agent/spawned":
            self.child_agents.append(dict(params))
        return changed

    def request_approval(self, params: dict[str, Any]) -> list[ViewItem]:
        approval_id = str(params["id"])
        self.pending_approval = dict(params)
        self._approval_item_id = f"approval:{approval_id}"
        return [
            self._upsert(
                {
                    "id": self._approval_item_id,
                    "type": "approval",
                    "status": "pending",
                    "name": params.get("tool", ""),
                    "content": "\n".join(params.get("commands", [])),
                    "metadata": params,
                }
            )
        ]

    def resolve_approval(self, approval_id: str, decision: str) -> list[ViewItem]:
        candidates = [self._approval_item_id, f"approval:{approval_id}"]
        if self.pending_approval:
            candidates.append(f"approval:{self.pending_approval['id']}")
        changed = []
        for item_id in candidates:
            if item_id in self.items:
                self.items[item_id].status = decision
                changed.append(self.items[item_id])
                break
        self.pending_approval = None
        self._approval_item_id = ""
        return changed

    @staticmethod
    def _thread_from_notification(thread: dict[str, Any]) -> dict[str, Any]:
        status = thread.get("status", {}).get("type", "idle")
        return {
            "id": thread["id"],
            "cwd": thread.get("cwd", ""),
            "status": "running" if status == "active" else "idle",
            "name": thread.get("name") or "",
            "git_info": thread.get("gitInfo") or {},
            "parent_thread_id": thread.get("parentThreadId"),
            "forked_from_id": thread.get("forkedFromId"),
            "created_at": thread.get("createdAt", 0),
            "updated_at": thread.get("updatedAt", 0),
        }

    @staticmethod
    def _turn_from_notification(turn: dict[str, Any], thread_id: str) -> dict[str, Any]:
        status = {"inProgress": "running"}.get(str(turn.get("status", "")), turn.get("status", ""))
        error = turn.get("error") or {}
        return {
            "id": turn["id"],
            "thread_id": thread_id,
            "status": status,
            "started_at": turn.get("startedAt"),
            "ended_at": turn.get("completedAt"),
            "error": error.get("message", ""),
        }

    @staticmethod
    def _item_from_notification(item: dict[str, Any]) -> dict[str, Any]:
        item_type = item["type"]
        if item_type == "userMessage":
            return {"id": item["id"], "type": "user_message", "content": item["content"]}
        if item_type == "agentMessage":
            return {"id": item["id"], "type": "assistant_message", "content": item["text"]}
        if item_type == "reasoning":
            return {
                "id": item["id"],
                "type": "reasoning",
                "summary": "".join(item["summary"]),
                "content": "".join(item["content"]),
            }
        if item_type == "reviewFinding":
            return {
                "id": item["id"],
                "type": "review_finding",
                "content": item.get("body", ""),
                "metadata": {key: item.get(key) for key in ("title", "body", "file", "start", "end", "priority")},
            }
        if item_type == "contextCompaction":
            return {"id": item["id"], "type": "compaction"}
        if item_type == "fileChange":
            changes = item.get("changes", [])
            return {
                "id": item["id"],
                "type": "tool",
                "name": "apply_patch",
                "content": "\n".join(change["path"] for change in changes),
                "output": "\n".join(change["diff"] for change in changes),
                "isError": item.get("status") in {"failed", "declined"},
                "metadata": {"changes": changes},
            }
        source = item.get("source", "agent")
        return {
            "id": item["id"],
            "type": "user_shell" if source == "userShell" else "tool",
            "name": "shell",
            "content": item.get("command", ""),
            "output": item.get("aggregatedOutput") or "",
            "isError": item.get("status") in {"failed", "declined"},
            "metadata": {
                "cwd": item.get("cwd", ""),
                "processId": item.get("processId"),
                "source": source,
                "returncode": item.get("exitCode"),
                "durationMs": item.get("durationMs"),
            },
        }

    @staticmethod
    def _notification_item_status(item: dict[str, Any], method: str) -> str:
        if method == "item/started":
            return "running"
        if item.get("type") == "agentMessage" and not item.get("text"):
            return "discarded"
        return {
            "inProgress": "running",
            "declined": "rejected",
        }.get(str(item.get("status", "completed")), str(item.get("status", "completed")))

    def visible_items(self, *, raw: bool = False) -> list[ViewItem]:
        return [self.items[item_id] for item_id in self.item_order if self.item_visible(self.items[item_id], raw=raw)]

    @staticmethod
    def item_visible(item: ViewItem, *, raw: bool = False) -> bool:
        if raw:
            return True
        if item.status == "discarded" or item.type in {"checkpoint", "model_response", "client_command"}:
            return False
        return item.type != "reasoning" or bool(item.content or item.summary or item.output)

    def _upsert(self, values: dict[str, Any]) -> ViewItem:
        item_id = str(values["id"])
        item_type = str(values.get("type", "item"))
        if item_id not in self.items:
            self.items[item_id] = ViewItem(item_id, item_type, str(values.get("status", "completed")))
            self.item_order.append(item_id)
        item = self.items[item_id]
        item.type = item_type
        item.update(values)
        if item.callId:
            self._call_items[item.callId] = item.id
        return item

    def _tool_item(self, data: dict[str, Any]) -> ViewItem:
        call_id = str(data.get("callId", ""))
        item_id = str(data.get("itemId") or self._call_items.get(call_id) or f"tool:{call_id}")
        return self._upsert({"id": item_id, "type": "tool", "callId": call_id, "name": data.get("name", "")})

    def _reduce(self, event: dict[str, Any]) -> list[ViewItem]:
        event_type = str(event.get("type", ""))
        data = event.get("data") or {}
        changed: list[ViewItem] = []
        if event_type == "thread/started":
            self.thread = dict(data.get("thread", data))
        elif event_type.startswith("thread/"):
            mapping = {
                "thread/name/updated": ("name", "name"),
                "thread/goal/updated": ("goal", "goal"),
                "thread/goal/cleared": ("goal", "goal"),
                "thread/model/updated": ("model", "model"),
                "thread/permissions/updated": ("permission_profile", "permissionProfile"),
            }
            if event_type in mapping:
                target, source = mapping[event_type]
                self.thread[target] = data.get(source, "")
            elif event_type == "thread/archived":
                self.thread["archived"] = True
            elif event_type == "thread/unarchived":
                self.thread["archived"] = False
        if event_type == "turn/started":
            turn = dict(data.get("turn", {}))
            if turn:
                self.turns[turn["id"]] = turn
            self.thread["status"] = "running"
        elif event_type.startswith("turn/") and event_type != "turn/started":
            turn_id = str(data.get("turnId") or event.get("turn_id") or "")
            if turn_id:
                turn = self.turns.setdefault(turn_id, {"id": turn_id})
                turn.update({"status": data.get("status", event_type.removeprefix("turn/")), "usage": data.get("usage", {})})
                if data.get("error"):
                    turn["error"] = data["error"]
                if data.get("usage") and turn_id not in self._usage_turns:
                    self._add_usage(self.usage, data["usage"])
                    self._usage_turns.add(turn_id)
            self.thread["status"] = "idle"
            if data.get("error"):
                changed.append(
                    self._upsert(
                        {
                            "id": f"error:{turn_id or event['id']}",
                            "type": "error",
                            "status": "completed",
                            "content": data["error"],
                        }
                    )
                )
        if event_type == "item/created":
            item = dict(data.get("item", {}))
            if item:
                item.setdefault("id", event["id"])
                item.setdefault("status", "completed")
                changed.append(self._upsert(item))
        elif event_type == "item/started":
            item = dict(data.get("item", data))
            item.setdefault("id", event["id"])
            item.setdefault("status", "in_progress")
            item.setdefault("metadata", {})["startedAtMs"] = round(float(event.get("timestamp", 0)) * 1000)
            changed.append(self._upsert(item))
        elif event_type == "item/delta":
            item_id = str(data["itemId"])
            item = self.items.get(item_id) or self._upsert({"id": item_id, "type": data.get("type", "item"), "status": "in_progress"})
            field_name = str(data.get("field", "content"))
            setattr(item, field_name, str(getattr(item, field_name, "")) + str(data.get("delta", "")))
            changed.append(item)
        elif event_type == "item/completed":
            item = dict(data.get("item", data))
            item.setdefault("id", event["id"])
            item.setdefault("status", "completed")
            completed_at = round(float(event.get("timestamp", 0)) * 1000)
            metadata = item.setdefault("metadata", {})
            metadata["completedAtMs"] = completed_at
            previous = self.items.get(str(item["id"]))
            if previous and previous.metadata.get("startedAtMs") is not None:
                metadata.setdefault("durationMs", completed_at - previous.metadata["startedAtMs"])
            changed.append(self._upsert(item))
        elif event_type == "item/tool_started":
            item = self._tool_item(data)
            item.update(data | {"status": "running", "metadata": {"startedAtMs": round(float(event.get("timestamp", 0)) * 1000)}})
            changed.append(item)
        elif event_type == "item/tool_completed":
            item = self._tool_item(data)
            completed_at = round(float(event.get("timestamp", 0)) * 1000)
            metadata = {"completedAtMs": completed_at}
            if item.metadata.get("startedAtMs") is not None:
                metadata["durationMs"] = completed_at - item.metadata["startedAtMs"]
            item.update(data | {"status": data.get("status", "completed"), "metadata": metadata})
            changed.append(item)
        elif event_type in {"approval/required", "item/approval_requested"}:
            approval_id = str(data.get("id") or data.get("callId") or event["id"])
            changed.extend(self.request_approval(dict(data) | {"id": approval_id}))
        elif event_type in {"approval/resolved", "item/approval_resolved"}:
            approval_id = str(data.get("id") or data.get("callId") or "")
            changed.extend(self.resolve_approval(approval_id, str(data.get("decision", "resolved"))))
        elif event_type == "agent/spawned":
            self.child_agents.append(dict(data))
        elif event_type == "model/call_failed":
            attempt_id = str(data.get("attemptId") or event["id"])
            content = [str(data.get("label") or "MODEL ATTEMPT REJECTED")]
            if data.get("reason"):
                content.append(f"reason: {data['reason']}")
            if data.get("head"):
                content.append(f"head: {data['head']}")
            if data.get("tail"):
                content.append(f"tail: {data['tail']}")
            changed.append(
                self._upsert(
                    {
                        "id": f"model-attempt:{attempt_id}",
                        "type": "model_attempt",
                        "status": "rejected",
                        "content": "\n".join(content),
                        "metadata": data,
                    }
                )
            )
        elif event_type in {"agent/checkpoint", "item/model_response", "client/command"}:
            changed.append(
                self._upsert(
                    {
                        "id": f"raw:{event['id']}",
                        "type": event_type.split("/")[-1].replace("client", "client_command"),
                        "content": str(data),
                    }
                )
            )
        if turn_id := event.get("turn_id"):
            for item in changed:
                item.metadata.setdefault("turnId", str(turn_id))
        return changed

    @staticmethod
    def _add_usage(total: dict[str, Any], usage: dict[str, Any]) -> None:
        for key, value in usage.items():
            if isinstance(value, dict):
                ThreadViewState._add_usage(total.setdefault(key, {}), value)
            elif isinstance(value, (int, float)) and not isinstance(value, bool):
                total[key] = total.get(key, 0) + value
