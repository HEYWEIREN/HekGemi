"""Permission decisions for structured tools."""

import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal
from uuid import uuid4

from minisweagent.codex_tools import Tool
from minisweagent.codex_types import ToolCall, ToolRisk

PolicyDecision = Literal["allow", "ask", "deny"]
ApprovalScope = Literal["once", "turn", "thread"]


@dataclass(frozen=True)
class ApprovalGrant:
    approved: bool
    scope: ApprovalScope = "once"


ApprovalHandler = Callable[[ToolCall, Tool], bool | ApprovalGrant]


@dataclass
class PendingApproval:
    id: str
    thread_id: str
    call: ToolCall
    tool: Tool
    grant: ApprovalGrant | None = None

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "threadId": self.thread_id,
            "callId": self.call.call_id,
            "tool": self.call.name,
            "argumentKeys": sorted(self.call.arguments),
            "commands": [str(self.call.arguments.get("command") or self.call.name)],
        }


class ApprovalBroker:
    def __init__(self, prompt: ApprovalHandler | None = None):
        self.prompt = prompt
        self.manager = None
        self._condition = threading.Condition()
        self._pending: dict[str, PendingApproval] = {}

    def request(self, thread_id: str, call: ToolCall, tool: Tool) -> ApprovalGrant:
        if self.prompt:
            response = self.prompt(call, tool)
            return response if isinstance(response, ApprovalGrant) else ApprovalGrant(bool(response))
        pending = PendingApproval(uuid4().hex, thread_id, call, tool)
        with self._condition:
            self._pending[pending.id] = pending
            if self.manager:
                turn = self.manager.store.active_turn(thread_id)
                self.manager.store.append_event(
                    "approval/required", thread_id, pending.to_dict(), turn_id=turn.id if turn else None
                )
        with self._condition:
            self._condition.wait_for(lambda: pending.grant is not None)
            self._pending.pop(pending.id, None)
        assert pending.grant is not None
        return pending.grant

    def resolve(self, request_id: str, decision: str, scope: ApprovalScope = "once", comment: str = "") -> dict:
        with self._condition:
            pending = self._pending.get(request_id)
            if pending is None or pending.grant is not None:
                raise RuntimeError("Approval request is no longer pending")
            pending.grant = ApprovalGrant(decision == "approve", scope)
            self._condition.notify_all()
        self._emit_resolved(pending, decision, scope, comment)
        return {"id": request_id, "decision": decision, "scope": scope, "comment": comment}

    def cancel_thread(self, thread_id: str) -> None:
        resolved = []
        with self._condition:
            for pending in self._pending.values():
                if pending.thread_id == thread_id and pending.grant is None:
                    pending.grant = ApprovalGrant(False)
                    resolved.append(pending)
            self._condition.notify_all()
        for pending in resolved:
            self._emit_resolved(pending, "reject", "once", "Cancelled with thread")

    def _emit_resolved(
        self, pending: PendingApproval, decision: str, scope: ApprovalScope, comment: str
    ) -> None:
        if self.manager:
            turn = self.manager.store.active_turn(pending.thread_id)
            self.manager.store.append_event(
                "approval/resolved",
                pending.thread_id,
                {"id": pending.id, "decision": decision, "scope": scope, "comment": comment},
                turn_id=turn.id if turn else None,
            )

    def pending(self, thread_id: str = "") -> list[dict]:
        with self._condition:
            return [
                item.to_dict()
                for item in self._pending.values()
                if not thread_id or item.thread_id == thread_id
            ]


@dataclass(frozen=True)
class PermissionPolicy:
    approval_policy: Literal["on-request", "never", "always"] = "on-request"
    plan_mode: bool = False
    rules: dict[ToolRisk, PolicyDecision] | None = None

    def risk_for(self, call: ToolCall, tool: Tool) -> ToolRisk:
        command = str(call.arguments.get("command", ""))
        if tool.name == "shell" and any(
            token in command for token in ("curl ", "wget ", "ssh ", "git push", "git clone")
        ):
            return "network"
        return tool.risk

    def decide(self, call: ToolCall, tool: Tool) -> PolicyDecision:
        if self.plan_mode and tool.risk != "read":
            return "deny"
        risk = self.risk_for(call, tool)
        if self.rules and risk in self.rules:
            return self.rules[risk]
        if self.approval_policy == "always":
            return "ask"
        if risk == "read":
            return "allow"
        if self.approval_policy == "never":
            return "allow"
        return "ask"

    def authorize(
        self, call: ToolCall, tool: Tool, approval_handler: ApprovalHandler | None
    ) -> tuple[PolicyDecision, ApprovalGrant | None]:
        decision = self.decide(call, tool)
        if decision == "deny":
            raise PermissionError(f"Tool '{tool.name}' is denied by policy")
        grant = None
        if decision == "ask":
            response = approval_handler(call, tool) if approval_handler else False
            grant = response if isinstance(response, ApprovalGrant) else ApprovalGrant(bool(response))
            if not grant.approved:
                raise PermissionError(f"Tool '{tool.name}' was not approved")
        return decision, grant
