import json
import threading
from pathlib import Path

import pytest

from minisweagent.app_server import AppServer
from minisweagent.runtime import ThreadManager, ThreadStore, ThreadViewState, TurnKind, TurnStatus


def events() -> list[dict]:
    return json.loads((Path(__file__).parents[1] / "test_data" / "canonical_events.json").read_text())


def test_reducer_orders_deduplicates_and_merges_item_lifecycles() -> None:
    state = ThreadViewState()
    source = events()
    for event in [source[0], source[1], source[3], source[2], *source[4:], source[6]]:
        state.apply_event(event)

    assert state.last_seq == 18
    assert state.items["assistant1"].content == "hello world"
    assert state.items["assistant1"].status == "completed"
    assert state.items["reasoning1"].summary == "checked"
    assert state.items["tool1"].output == "passed"
    assert state.items["tool1"].status == "completed"
    assert state.pending_approval is None
    assert state.thread["status"] == "idle"
    assert state.usage == {"input_tokens": 4, "output_tokens": 2}
    assert state.item_order.count("assistant1") == 1
    assert {item.metadata.get("turnId") for item in state.visible_items()} == {"turn1"}
    assert "model_response" not in [item.type for item in state.visible_items()]
    assert "model_response" in [item.type for item in state.visible_items(raw=True)]


def test_resume_restores_history_and_continues_from_cursor() -> None:
    source = events()
    state = ThreadViewState()
    state.load_resume(
        {
            "thread": {"id": "t1", "status": "running"},
            "turns": [{"id": "turn1", "status": "running", "usage": {}}],
            "events": source[:8],
            "usage": {},
        }
    )
    for event in source[8:]:
        state.apply_event(event)

    assert [item.type for item in state.visible_items()] == [
        "user_message",
        "assistant_message",
        "reasoning",
        "tool",
        "approval",
        "error",
    ]
    assert state.last_seq == 18


def test_official_approval_request_replaces_resumed_internal_pending_event() -> None:
    state = ThreadViewState()
    state.apply_event(
        {
            "id": "event",
            "seq": 1,
            "type": "approval/required",
            "data": {"id": "approval", "tool": "shell", "commands": ["git push"]},
        }
    )

    state.apply_notification(
        "item/commandExecution/requestApproval",
        {
            "id": "approval",
            "serverRequestId": "approval:approval",
            "tool": "shell",
            "commands": ["git push"],
        },
    )

    assert state.pending_approval and state.pending_approval["serverRequestId"] == "approval:approval"
    assert state.item_order.count("approval:approval") == 1


def test_reducer_hides_rejected_stream_content_and_shows_compact_attempt() -> None:
    state = ThreadViewState()
    source = [
        {"id": "e1", "seq": 1, "type": "item/started", "data": {"item": {"id": "a1", "type": "assistant_message"}}},
        {"id": "e2", "seq": 2, "type": "item/delta", "data": {"itemId": "a1", "type": "assistant_message", "delta": "full failed output"}},
        {"id": "e3", "seq": 3, "type": "item/completed", "data": {"item": {"id": "a1", "type": "assistant_message", "status": "discarded"}}},
        {
            "id": "e4",
            "seq": 4,
            "type": "model/call_failed",
            "data": {"attemptId": "attempt1", "label": "MODEL ATTEMPT #1 REJECTED", "reason": "missing tool", "head": "first", "tail": "last"},
        },
    ]
    for event in source:
        state.apply_event(event)

    assert [(item.type, item.content) for item in state.visible_items()] == [
        ("model_attempt", "MODEL ATTEMPT #1 REJECTED\nreason: missing tool\nhead: first\ntail: last")
    ]
    assert state.items["a1"].content == "full failed output"
    assert state.items["a1"] in state.visible_items(raw=True)


def test_manual_compaction_uses_the_canonical_item_lifecycle(tmp_path: Path) -> None:
    class Compactor:
        @staticmethod
        def compact(thread, emit, cancelled):
            return "durable summary", None, {"input_tokens": 2, "output_tokens": 1}

    manager = ThreadManager(ThreadStore(tmp_path / "state"), Compactor())
    thread = manager.create_thread(tmp_path)

    turn = manager.compact(thread.id, background=False)
    assert turn.status == TurnStatus.COMPLETED
    assert turn.kind == TurnKind.COMPACT
    events = manager.store.events(thread.id)[-4:]
    assert [event.type for event in events] == [
        "turn/started",
        "item/started",
        "item/completed",
        "turn/completed",
    ]
    assert all(event.turn_id == turn.id for event in events)
    assert turn.usage == {"input_tokens": 2, "output_tokens": 1}

    state = ThreadViewState()
    state.load_resume(AppServer(manager).dispatch("thread/resume", {"threadId": thread.id}))
    assert [(item.type, item.content) for item in state.visible_items()] == [("compaction", "durable summary")]


def test_failed_manual_compaction_closes_its_turn(tmp_path: Path) -> None:
    class FailingCompactor:
        @staticmethod
        def compact(thread, emit, cancelled):
            raise RuntimeError("compaction failed")

    manager = ThreadManager(ThreadStore(tmp_path / "state"), FailingCompactor())
    thread = manager.create_thread(tmp_path)

    with pytest.raises(RuntimeError, match="compaction failed"):
        manager.compact(thread.id, background=False)

    assert manager.store.turns(thread.id)[-1].status == TurnStatus.FAILED
    assert manager.store.get_thread(thread.id).status.value == "idle"
    assert manager.store.events(thread.id)[-2].data["item"]["status"] == "failed"


def test_app_server_compaction_returns_before_model_finishes(tmp_path: Path) -> None:
    started = threading.Event()
    release = threading.Event()

    class BlockingCompactor:
        @staticmethod
        def compact(thread, emit, cancelled):
            started.set()
            release.wait(2)
            return "summary", None, {}

    manager = ThreadManager(ThreadStore(tmp_path / "state"), BlockingCompactor())
    thread = manager.create_thread(tmp_path)

    assert AppServer(manager).dispatch("thread/compact/start", {"threadId": thread.id}) == {}
    assert started.wait(1)
    turn = manager.store.active_turn(thread.id)
    assert turn and turn.status == TurnStatus.RUNNING
    release.set()

    assert manager.wait_turn(turn.id, 2).status == TurnStatus.COMPLETED
