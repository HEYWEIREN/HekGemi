"""Adapter between persistent turns and the reusable Codex agent loop."""

import json
import re
import threading
from collections.abc import Callable
from dataclasses import replace

from minisweagent.agents.codex import CodexAgent
from minisweagent.codex_input import UserInput
from minisweagent.runtime.manager import TurnOutcome
from minisweagent.runtime.store import ThreadStore
from minisweagent.runtime.types import Event, Thread, Turn, TurnKind, TurnStatus, new_id

AgentFactory = Callable[[Thread], CodexAgent]


class CodexTurnExecutor:
    def __init__(self, factory: AgentFactory, store: ThreadStore | None = None):
        self.factory = factory
        self.store = store
        self._agents: dict[str, CodexAgent] = {}
        self._lock = threading.Lock()

    def _agent(self, thread: Thread) -> CodexAgent:
        with self._lock:
            if thread.id not in self._agents:
                agent = self.factory(thread)
                if self.store:
                    checkpoint = next(
                        (
                            event
                            for event in reversed(self.store.events(thread.id))
                            if event.type == "agent/checkpoint"
                        ),
                        None,
                    )
                    if checkpoint:
                        agent.restore_state(checkpoint.data["state"])
                self._agents[thread.id] = agent
            return self._agents[thread.id]

    @staticmethod
    def _model_kwargs(
        thread: Thread, turn: Turn, responses_metadata: dict[str, str] | None = None
    ) -> dict:
        metadata = {
            "session_id": thread.parent_thread_id or thread.id,
            "thread_id": thread.id,
            "turn_id": turn.id,
            "window_id": thread.id,
            "request_kind": "turn",
            "turn_started_at_unix_ms": int(turn.started_at * 1000),
            "sandbox": thread.permission_profile,
        }
        if thread.forked_from_id:
            metadata["forked_from_thread_id"] = thread.forked_from_id
        if thread.parent_thread_id:
            metadata["parent_thread_id"] = thread.parent_thread_id
        metadata |= (
            turn.context.get("responsesapiClientMetadata", {})
            if responses_metadata is None
            else responses_metadata
        )
        kwargs = {
            "extra_headers": {
                "x-codex-turn-metadata": json.dumps(metadata, ensure_ascii=True, separators=(",", ":"))
            }
        }
        if (schema := turn.context.get("outputSchema")) is not None:
            kwargs["text"] = {
                "format": {
                    "name": "codex_output_schema",
                    "type": "json_schema",
                    "strict": True,
                    "schema": schema,
                }
            }
        return kwargs

    def __call__(
        self,
        thread: Thread,
        turn: Turn,
        user_input: UserInput,
        emit: Callable[[str, dict], Event],
        cancelled: threading.Event,
    ) -> TurnOutcome:
        review = turn.kind == TurnKind.REVIEW
        agent = self.factory(replace(thread, permission_profile="read-only")) if review else self._agent(thread)
        final_item_emitted = False

        def agent_emit(event_type: str, data: dict) -> Event:
            nonlocal final_item_emitted
            item = data.get("item", {})
            if (
                event_type in {"item/created", "item/completed"}
                and item.get("type") == "assistant_message"
                and item.get("status") != "discarded"
            ):
                final_item_emitted = True
            return emit(event_type, data)

        agent.event_sink = agent_emit
        finished = threading.Event()

        def forward_cancellation() -> None:
            while not finished.wait(0.05):
                if cancelled.is_set():
                    agent.cancel()
                    return

        watcher = threading.Thread(target=forward_cancellation, daemon=True)
        watcher.start()
        try:
            result = agent.run_turn(
                user_input,
                model_kwargs=self._model_kwargs(thread, turn),
                additional_context=turn.context.get("additionalContext", {}),
            )
        finally:
            finished.set()
            watcher.join(0.1)
            if review:
                agent.close_session()
                self.close(thread.id)

        status = {
            "completed": TurnStatus.COMPLETED,
            "cancelled": TurnStatus.INTERRUPTED,
            "failed": TurnStatus.FAILED,
            "limited": TurnStatus.LIMITED,
        }[result.status]
        if (review or thread.git_info.get("role") == "reviewer") and result.submission:
            match = re.search(r"\[[\s\S]*\]", result.submission)
            if match:
                try:
                    findings = json.loads(match.group())
                except json.JSONDecodeError:
                    findings = []
                for finding in findings if isinstance(findings, list) else []:
                    if isinstance(finding, dict):
                        emit("item/created", {"item": {"id": new_id(), "type": "review_finding", **finding}})
        return TurnOutcome(
            result.submission,
            result.usage | {"cost": result.cost, "modelCalls": result.n_calls},
            status,
            result.error,
            final_item_emitted,
        )

    def close(self, thread_id: str) -> None:
        with self._lock:
            agent = self._agents.pop(thread_id, None)
        if agent:
            agent.close_session()

    def get_agent(self, thread_id: str) -> CodexAgent | None:
        return self._agents.get(thread_id)

    def steer(
        self,
        thread_id: str,
        content: UserInput,
        *,
        responses_metadata: dict[str, str] | None = None,
        additional_context: dict[str, dict[str, str]] | None = None,
    ) -> None:
        agent = self.get_agent(thread_id)
        if agent is None:
            raise RuntimeError("Thread agent is not running")
        if self.store is None or (turn := self.store.active_turn(thread_id)) is None:
            raise RuntimeError("Thread has no active persisted turn")
        agent.steer(
            content,
            model_kwargs=self._model_kwargs(
                self.store.get_thread(thread_id), turn, responses_metadata or {}
            ),
            additional_context=additional_context or {},
        )

    def compact(
        self,
        thread: Thread,
        emit: Callable[[str, dict], Event],
        cancelled: threading.Event,
    ) -> tuple[str, dict, dict]:
        agent = self._agent(thread)
        event_sink, agent.event_sink = agent.event_sink, emit
        finished = threading.Event()

        def forward_cancellation() -> None:
            while not finished.wait(0.05):
                if cancelled.is_set():
                    agent.cancel()
                    return

        watcher = threading.Thread(target=forward_cancellation, daemon=True)
        watcher.start()
        try:
            summary, usage = agent.compact_with_model(emit_item=False)
        finally:
            finished.set()
            watcher.join(0.1)
            agent.event_sink = event_sink
        return summary, agent.snapshot_state(), usage
