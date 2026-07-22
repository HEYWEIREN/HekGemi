"""Web-oriented agent with event delivery and human approval support."""

import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from uuid import uuid4

from minisweagent.agents.codex import CodexAgent, CodexAgentConfig
from minisweagent.agents.default import AgentConfig, DefaultAgent
from minisweagent.codex_policy import ApprovalGrant, ApprovalScope
from minisweagent.codex_tools import Tool
from minisweagent.codex_types import ToolCall
from minisweagent.exceptions import FormatError, InterruptAgentFlow, UserInterruption
from minisweagent.models.utils.content_string import get_content_string

EventSink = Callable[[str, dict], None]


class WebAgentConfig(AgentConfig):
    mode: Literal["confirm", "yolo"] = "confirm"


@dataclass(frozen=True)
class ApprovalRequest:
    id: str
    commands: list[str]


@dataclass(frozen=True)
class ApprovalDecision:
    decision: Literal["approve", "reject", "cancel"]
    comment: str = ""
    scope: ApprovalScope = "once"


class ApprovalGate:
    def __init__(self) -> None:
        self._condition = threading.Condition()
        self._pending: ApprovalRequest | None = None
        self._decision: ApprovalDecision | None = None
        self._cancelled = False

    @property
    def cancelled(self) -> bool:
        with self._condition:
            return self._cancelled

    @property
    def pending(self) -> ApprovalRequest | None:
        with self._condition:
            return self._pending if self._decision is None else None

    def open(self, commands: list[str]) -> ApprovalRequest:
        with self._condition:
            if self._cancelled:
                return ApprovalRequest("", commands)
            self._pending = ApprovalRequest(uuid4().hex, commands)
            self._decision = None
            return self._pending

    def wait(self, request_id: str) -> ApprovalDecision:
        with self._condition:
            self._condition.wait_for(
                lambda: (
                    self._cancelled
                    or self._decision is not None
                    or self._pending is None
                    or self._pending.id != request_id
                )
            )
            if self._cancelled:
                return ApprovalDecision("cancel")
            decision = self._decision or ApprovalDecision("cancel")
            self._pending = None
            self._decision = None
            return decision

    def decide(
        self,
        request_id: str,
        decision: Literal["approve", "reject"],
        comment: str = "",
        scope: ApprovalScope = "once",
    ) -> bool:
        with self._condition:
            if self._pending is None or self._pending.id != request_id or self._decision is not None:
                return False
            self._decision = ApprovalDecision(decision, comment, scope)
            self._condition.notify_all()
            return True

    def cancel(self) -> None:
        with self._condition:
            self._cancelled = True
            self._condition.notify_all()


class WebAgent(DefaultAgent):
    def __init__(
        self,
        *args,
        event_sink: EventSink,
        approval_gate: ApprovalGate,
        run_metadata: dict,
        config_class=WebAgentConfig,
        **kwargs,
    ):
        super().__init__(*args, config_class=config_class, **kwargs)
        self.event_sink = event_sink
        self.approval_gate = approval_gate
        self.run_metadata = run_metadata

    def _check_cancelled(self) -> None:
        if self.approval_gate.cancelled:
            raise InterruptAgentFlow(
                {
                    "role": "exit",
                    "content": "Cancelled by user",
                    "extra": {"exit_status": "Cancelled", "submission": ""},
                }
            )

    def add_messages(self, *messages: dict) -> list[dict]:
        added = super().add_messages(*messages)
        for message in added:
            self.event_sink("message", {"message": message, "content": get_content_string(message)})
        return added

    def query(self) -> dict:
        self._check_cancelled()
        message = super().query()
        self._check_cancelled()
        return message

    def step(self) -> list[dict]:
        try:
            return super().step()
        except FormatError as error:
            final = self._repeated_text_submission(error)
            if final is None:
                raise
            message, submission = final
            return self.add_messages(
                message,
                {
                    "role": "exit",
                    "content": submission,
                    "extra": {"exit_status": "Submitted", "submission": submission},
                },
            )

    def _repeated_text_submission(self, error: FormatError) -> tuple[dict, str] | None:
        if self.n_consecutive_format_errors < 1 or not any(
            "returncode" in message.get("extra", {}) for message in self.messages
        ):
            return None
        for error_message in error.messages:
            response = error_message.get("extra", {}).get("response")
            if not isinstance(response, dict) or not response.get("choices"):
                continue
            choice = response["choices"][0]
            message = choice.get("message", {})
            if choice.get("finish_reason") != "stop" or message.get("tool_calls"):
                continue
            submission = get_content_string(message).strip()
            if submission:
                message = dict(message)
                message["extra"] = {"actions": [], "response": response}
                return message, submission
        return None

    def execute_actions(self, message: dict) -> list[dict]:
        actions = message.get("extra", {}).get("actions", [])
        commands = [action["command"] for action in actions]
        outputs = []
        try:
            self._check_cancelled()
            if actions and self.config.mode == "confirm":
                request = self.approval_gate.open(commands)
                self._check_cancelled()
                self.event_sink("approval_required", {"id": request.id, "commands": request.commands})
                decision = self.approval_gate.wait(request.id)
                if decision.decision == "cancel":
                    self._check_cancelled()
                if decision.decision == "reject":
                    reason = decision.comment.strip() or "Rejected by user"
                    raise UserInterruption(
                        {
                            "role": "user",
                            "content": f"Commands not executed. The user rejected them: {reason}",
                            "extra": {"interrupt_type": "UserRejection"},
                        }
                    )
            for action in actions:
                self._check_cancelled()
                outputs.append(self.env.execute(action))
                self._check_cancelled()
        finally:
            result = self.add_messages(
                *self.model.format_observation_messages(message, outputs, self.get_template_vars())
            )
        return result

    def serialize(self, *extra_dicts) -> dict:
        return super().serialize({"info": {"web_run": self.run_metadata}}, *extra_dicts)

    def save(self, path: Path | None, *extra_dicts) -> dict:
        return super().save(path, *extra_dicts)


class WebCodexAgentConfig(CodexAgentConfig):
    mode: Literal["confirm", "yolo"] = "confirm"


class WebCodexAgent(CodexAgent):
    def __init__(
        self,
        *args,
        event_sink: EventSink,
        approval_gate: ApprovalGate,
        run_metadata: dict,
        config_class=WebCodexAgentConfig,
        **kwargs,
    ):
        mode = kwargs.get("mode", "confirm")
        kwargs["approval_policy"] = "on-request" if mode == "confirm" else "never"
        super().__init__(*args, approval_handler=self._approve, config_class=config_class, **kwargs)
        self.event_sink = event_sink
        self.approval_gate = approval_gate
        self.run_metadata = run_metadata

    def _approve(self, call: ToolCall, tool: Tool) -> ApprovalGrant:
        request = self.approval_gate.open([f"{call.name} ({', '.join(sorted(call.arguments))})"])
        self.event_sink(
            "approval_required",
            {
                "id": request.id,
                "commands": request.commands,
                "tool": call.name,
                "argumentKeys": sorted(call.arguments),
            },
        )
        decision = self.approval_gate.wait(request.id)
        return ApprovalGrant(decision.decision == "approve", decision.scope)

    def _check_cancelled(self) -> None:
        if self.approval_gate.cancelled:
            self.cancel()
        super()._check_cancelled()

    def add_messages(self, *messages: dict) -> list[dict]:
        added = super().add_messages(*messages)
        if hasattr(self, "event_sink"):
            for message in added:
                self.event_sink("message", {"message": message, "content": get_content_string(message)})
        return added

    def serialize(self, *extra_dicts) -> dict:
        return super().serialize({"info": {"web_run": self.run_metadata}}, *extra_dicts)
