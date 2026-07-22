import asyncio
import json
import sqlite3
import subprocess
import threading
import uuid
from copy import deepcopy
from pathlib import Path

import pytest

from minisweagent.agents.codex import CodexAgent
from minisweagent.app_server import AppServer
from minisweagent.codex_input import user_input_text
from minisweagent.codex_policy import ApprovalBroker
from minisweagent.codex_tools import FunctionTool, object_schema
from minisweagent.codex_types import ToolCall
from minisweagent.environments.local import LocalEnvironment
from minisweagent.models.test_models import DeterministicResponseAPIToolcallModel
from minisweagent.runtime import (
    CodexTurnExecutor,
    ThreadManager,
    ThreadStore,
    ThreadViewState,
    TurnKind,
    TurnStatus,
    new_id,
)
from minisweagent.runtime.manager import TurnOutcome
from minisweagent.runtime.protocol_v2 import validate_server_notification_params
from minisweagent.runtime.wire import item_to_codex


def echo_executor(thread, turn, user_input, emit, cancelled):
    emit("item/created", {"item": {"id": new_id(), "type": "reasoning", "summary": "echo"}})
    return TurnOutcome(f"reply: {user_input_text(user_input)}", {"input_tokens": 1, "output_tokens": 1})


def agent_message_response(message_id: str, content: str) -> dict:
    return {
        "object": "response",
        "output": [
            {
                "id": message_id,
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": content}],
            }
        ],
        "extra": {"actions": [], "cost": 0},
    }


def test_uuid7_is_valid_and_time_sortable() -> None:
    identifiers = [new_id() for _ in range(20)]
    assert all(uuid.UUID(identifier).version == 7 for identifier in identifiers)
    assert identifiers == sorted(identifiers)


def test_store_migrates_v1_turns_to_persisted_regular_kind(tmp_path: Path) -> None:
    home = tmp_path / "state"
    home.mkdir()
    db = sqlite3.connect(home / "state.sqlite3")
    db.executescript(
        """
        CREATE TABLE schema_meta (version INTEGER NOT NULL);
        INSERT INTO schema_meta VALUES (1);
        CREATE TABLE turns (
            id TEXT PRIMARY KEY,
            thread_id TEXT NOT NULL,
            status TEXT NOT NULL,
            started_at REAL NOT NULL,
            ended_at REAL,
            usage TEXT NOT NULL,
            error TEXT NOT NULL,
            final_output TEXT NOT NULL
        );
        """
    )
    db.close()

    store = ThreadStore(home)
    assert store.db.execute("SELECT version FROM schema_meta").fetchone()["version"] == 4
    assert "kind" in {row["name"] for row in store.db.execute("PRAGMA table_info(turns)")}
    assert "context" in {row["name"] for row in store.db.execute("PRAGMA table_info(turns)")}
    assert "reasoning_effort" in {row["name"] for row in store.db.execute("PRAGMA table_info(threads)")}
    assert "additional_context" in {row["name"] for row in store.db.execute("PRAGMA table_info(threads)")}
    thread = store.create_thread(tmp_path)
    turn = store.start_turn(thread.id, "work")
    assert turn.kind == TurnKind.REGULAR
    assert turn.context["approvalPolicy"] == "on-request"


def test_store_migrates_v3_threads_to_persisted_additional_context(tmp_path: Path) -> None:
    home = tmp_path / "state"
    store = ThreadStore(home)
    thread = store.create_thread(tmp_path)
    store.close()
    db = sqlite3.connect(home / "state.sqlite3")
    db.execute("ALTER TABLE threads DROP COLUMN additional_context")
    db.execute("UPDATE schema_meta SET version = 3")
    db.commit()
    db.close()

    store = ThreadStore(home)
    assert store.db.execute("SELECT version FROM schema_meta").fetchone()[0] == 4
    assert store.get_thread(thread.id).additional_context == {}


def test_thread_runs_one_hundred_turns_and_survives_restarts(tmp_path: Path) -> None:
    home = tmp_path / "state"
    manager = ThreadManager(ThreadStore(home), echo_executor)
    thread = manager.create_thread(tmp_path, name="long session")

    for index in range(40):
        assert manager.start_turn(thread.id, f"turn {index}", background=False).status == TurnStatus.COMPLETED
    manager.store.close()

    manager = ThreadManager(ThreadStore(home), echo_executor)
    for index in range(40, 70):
        assert manager.start_turn(thread.id, f"turn {index}", background=False).status == TurnStatus.COMPLETED
    manager.store.close()

    manager = ThreadManager(ThreadStore(home), echo_executor)
    for index in range(70, 100):
        assert manager.start_turn(thread.id, f"turn {index}", background=False).status == TurnStatus.COMPLETED

    assert len(manager.store.turns(thread.id)) == 100
    assert all(turn.status == TurnStatus.COMPLETED for turn in manager.store.turns(thread.id))
    assert manager.store.get_thread(thread.id).status.value == "idle"
    assert manager.store.integrity()["database"] == "ok"
    assert manager.read_thread(thread.id)["usage"] == {"input_tokens": 100, "output_tokens": 100}


def test_restart_interrupts_unfinished_tool_without_replay(tmp_path: Path) -> None:
    home = tmp_path / "state"
    store = ThreadStore(home)
    thread = store.create_thread(tmp_path)
    turn = store.start_turn(thread.id, "write something")
    store.append_event(
        "item/tool_started",
        thread.id,
        {"callId": "write-1", "name": "apply_patch", "sideEffecting": True},
        turn_id=turn.id,
    )
    store.close()

    manager = ThreadManager(ThreadStore(home), echo_executor)

    assert manager.store.get_turn(turn.id).status == TurnStatus.INTERRUPTED
    assert manager.store.get_thread(thread.id).status.value == "idle"
    assert [event.type for event in manager.store.events(thread.id)] == [
        "thread/started",
        "turn/started",
        "item/created",
        "item/tool_started",
        "item/tool_interrupted",
        "turn/interrupted",
    ]
    assert manager.start_turn(thread.id, "continue", background=False).status == TurnStatus.COMPLETED


def test_fork_copies_completed_items_and_keeps_source_unchanged(tmp_path: Path) -> None:
    manager = ThreadManager(ThreadStore(tmp_path / "state"), echo_executor)
    source = manager.create_thread(tmp_path, name="source")
    turn = manager.start_turn(source.id, "first", background=False)
    fork = manager.fork(source.id, last_turn_id=turn.id)

    assert fork.forked_from_id == source.id
    assert manager.store.get_thread(source.id).name == "source"
    fork_items = manager.read_thread(fork.id, include_items=True)["items"]
    assert [item["type"] for item in fork_items] == ["user_message", "reasoning", "assistant_message"]
    assert len(manager.store.turns(fork.id)) == 1
    assert {item["metadata"]["turnId"] for item in fork_items} == {manager.store.turns(fork.id)[0].id}


def test_fork_before_turn_preserves_source_and_can_branch_before_first_turn(tmp_path: Path) -> None:
    manager = ThreadManager(ThreadStore(tmp_path / "state"), echo_executor)
    source = manager.create_thread(tmp_path)
    first = manager.start_turn(source.id, "first", background=False)
    second = manager.start_turn(source.id, "second", background=False)

    before_second = manager.fork(source.id, before_turn_id=second.id)
    before_first = manager.fork(source.id, before_turn_id=first.id)

    assert [turn.final_output for turn in manager.store.turns(before_second.id)] == ["reply: first"]
    assert [
        user_input_text(item["content"])
        for item in manager.read_thread(before_second.id, include_items=True)["items"]
        if item["type"] == "user_message"
    ] == ["first"]
    assert manager.store.turns(before_first.id) == []
    assert manager.read_thread(before_first.id, include_items=True)["items"] == []
    assert len(manager.store.turns(source.id)) == 2


def test_fork_copies_streamed_assistant_and_tool_lifecycles(tmp_path: Path) -> None:
    manager = ThreadManager(ThreadStore(tmp_path / "state"))
    source = manager.create_thread(tmp_path)
    turn = manager.store.start_turn(source.id, "run")
    manager.store.append_event(
        "item/started",
        source.id,
        {"item": {"id": "answer", "type": "assistant_message", "status": "in_progress"}},
        turn_id=turn.id,
    )
    manager.store.append_event(
        "item/delta",
        source.id,
        {"itemId": "answer", "type": "assistant_message", "delta": "done"},
        turn_id=turn.id,
    )
    manager.store.append_event(
        "item/completed",
        source.id,
        {"item": {"id": "answer", "type": "assistant_message", "status": "completed", "content": "done"}},
        turn_id=turn.id,
    )
    manager.store.append_event(
        "item/tool_started",
        source.id,
        {"itemId": "tool", "callId": "call", "name": "shell", "inputPreview": "$ pytest"},
        turn_id=turn.id,
    )
    manager.store.append_event(
        "item/tool_completed",
        source.id,
        {"itemId": "tool", "callId": "call", "name": "shell", "output": "passed"},
        turn_id=turn.id,
    )
    manager.store.finish_turn(turn.id, TurnStatus.COMPLETED, create_final_item=False)

    fork = manager.fork(source.id, last_turn_id=turn.id)

    assert [
        (
            item["type"],
            user_input_text(item["content"])
            if item["type"] == "user_message"
            else item.get("content") or item.get("output"),
        )
        for item in manager.read_thread(fork.id, include_items=True)["items"]
    ] == [
        ("user_message", "run"),
        ("assistant_message", "done"),
        ("tool", "passed"),
    ]


def test_fork_preserves_terminal_failures_and_model_activity_before_boundary(tmp_path: Path) -> None:
    manager = ThreadManager(ThreadStore(tmp_path / "state"), echo_executor)
    source = manager.create_thread(tmp_path)
    failed = manager.store.start_turn(source.id, "failed prompt")
    manager.store.append_event("model/call_started", source.id, {"attemptId": "a1"}, turn_id=failed.id)
    manager.store.append_event("model/call_completed", source.id, {"attemptId": "a1"}, turn_id=failed.id)
    manager.store.finish_turn(failed.id, TurnStatus.FAILED, error="model failed", create_final_item=False)
    second = manager.start_turn(source.id, "second", background=False)

    fork = manager.fork(source.id, before_turn_id=second.id)
    events = manager.store.events(fork.id)
    state = ThreadViewState()
    state.load_resume(AppServer(manager).dispatch("thread/resume", {"threadId": fork.id}))

    assert [turn.status for turn in manager.store.turns(fork.id)] == [TurnStatus.FAILED]
    assert {event.type for event in events} >= {
        "turn/started",
        "model/call_started",
        "model/call_completed",
        "turn/failed",
    }
    assert [
        (item.type, user_input_text(item.content) if item.type == "user_message" else item.content)
        for item in state.visible_items()
    ] == [
        ("user_message", "failed prompt"),
        ("error", "model failed"),
    ]


def test_fork_rejects_invalid_or_ambiguous_boundaries_without_creating_thread(tmp_path: Path) -> None:
    manager = ThreadManager(ThreadStore(tmp_path / "state"), echo_executor)
    source = manager.create_thread(tmp_path)
    turn = manager.start_turn(source.id, "first", background=False)

    with pytest.raises(ValueError, match="either"):
        manager.fork(source.id, last_turn_id=turn.id, before_turn_id=turn.id)
    with pytest.raises(ValueError, match="does not belong"):
        manager.fork(source.id, before_turn_id=new_id())

    assert [thread["id"] for thread in manager.list_threads()] == [source.id]


def test_archived_thread_is_readable_but_cannot_start_turn(tmp_path: Path) -> None:
    manager = ThreadManager(ThreadStore(tmp_path / "state"), echo_executor)
    thread = manager.create_thread(tmp_path)
    assert manager.archive(thread.id).archived is True
    assert manager.read_thread(thread.id)["thread"]["id"] == thread.id
    with pytest.raises(RuntimeError, match="not idle"):
        manager.start_turn(thread.id, "blocked", background=False)
    assert manager.unarchive(thread.id).archived is False
    assert manager.start_turn(thread.id, "allowed", background=False).status == TurnStatus.COMPLETED


def test_interrupt_releases_thread_for_follow_up(tmp_path: Path) -> None:
    started = threading.Event()
    release = threading.Event()

    def blocking_executor(thread, turn, user_input, emit, cancelled):
        started.set()
        release.wait(2)
        return TurnOutcome("too late")

    manager = ThreadManager(ThreadStore(tmp_path / "state"), blocking_executor)
    thread = manager.create_thread(tmp_path)
    turn = manager.start_turn(thread.id, "wait")
    assert started.wait(1)

    with pytest.raises(RuntimeError, match="does not match turnId"):
        manager.interrupt_turn(thread.id, "stale-turn")
    assert manager.store.active_turn(thread.id) is not None
    assert AppServer(manager).dispatch(
        "turn/interrupt", {"threadId": thread.id, "turnId": turn.id}
    ) == {}
    release.set()
    assert manager.wait_turn(turn.id, 2).status == TurnStatus.INTERRUPTED
    assert [
        event.type for event in manager.store.events(thread.id, turn_id=turn.id)
    ].count("turn/interrupted") == 1
    manager.executor = echo_executor
    assert manager.start_turn(thread.id, "next", background=False).status == TurnStatus.COMPLETED


def test_executor_cannot_emit_core_owned_turn_events(tmp_path: Path) -> None:
    def invalid_executor(thread, turn, user_input, emit, cancelled):
        emit("turn/completed", {"turnId": turn.id})
        return TurnOutcome("invalid")

    manager = ThreadManager(ThreadStore(tmp_path / "state"), invalid_executor)
    thread = manager.create_thread(tmp_path)

    turn = manager.start_turn(thread.id, "run", background=False)

    assert turn.status == TurnStatus.FAILED
    assert [event.type for event in manager.store.events(thread.id, turn_id=turn.id)] == [
        "turn/started",
        "item/created",
        "turn/failed",
    ]


def test_app_server_thread_turn_and_event_contract(tmp_path: Path) -> None:
    manager = ThreadManager(ThreadStore(tmp_path / "state"), echo_executor)
    server = AppServer(manager)

    assert server.handle([])["error"]["code"] == -32600
    assert server.handle({"id": True, "method": "initialize"})["error"]["code"] == -32600
    assert server.handle({"id": 0, "method": "initialize", "extra": True})["error"]["code"] == -32600

    initialized = server.handle(
        {
            "id": 1,
            "method": "initialize",
            "params": {
                "clientInfo": {"name": "test", "title": None, "version": "1"},
                "capabilities": None,
            },
        }
    )
    assert initialized["result"]["protocolVersion"] == "2.0"
    assert initialized["result"]["userAgent"] == "HekGemi/0.1"
    assert initialized["result"]["codexHome"] == str(tmp_path / "state")
    assert initialized["result"]["platformFamily"] in {"unix", "windows"}
    assert "jsonrpc" not in initialized
    assert server.handle({"method": "initialized", "params": {}}) is None
    assert server.initialized is True

    invalid = server.handle({"id": 2, "method": "thread/read", "params": {}})
    assert invalid["error"]["code"] == -32602
    assert "threadId" in invalid["error"]["message"]

    unknown = server.handle({"id": 3, "method": "thread/read", "params": {"threadId": "x", "extra": True}})
    assert unknown["error"]["code"] == -32602
    assert "extra" in unknown["error"]["message"]

    wrong_type = server.handle({"id": 4, "method": "thread/read", "params": {"threadId": 7}})
    assert wrong_type["error"]["code"] == -32602
    assert "must be string" in wrong_type["error"]["message"]

    created = server.handle(
        {
            "id": 5,
            "method": "thread/start",
            "params": {"cwd": str(tmp_path), "name": "rpc"},
        }
    )
    thread_id = created["result"]["thread"]["id"]
    started = server.handle(
        {
            "jsonrpc": "2.0",
            "id": 6,
            "method": "turn/start",
            "params": {
                "threadId": thread_id,
                "input": [{"type": "text", "text": "hello", "text_elements": []}],
            },
        }
    )
    turn_id = started["result"]["turn"]["id"]
    assert manager.wait_turn(turn_id, 2).status == TurnStatus.COMPLETED
    invalid_input = server.handle(
        {
            "id": 61,
            "method": "turn/start",
            "params": {"threadId": thread_id, "input": [{"type": "image", "detail": "high"}]},
        }
    )
    assert invalid_input["error"]["code"] == -32602
    assert "must be UserInput[]" in invalid_input["error"]["message"]

    read = server.handle(
        {
            "jsonrpc": "2.0",
            "id": 7,
            "method": "thread/read",
            "params": {"threadId": thread_id, "includeTurns": True, "includeItems": True},
        }
    )["result"]
    assert read["turns"][0]["status"] == "completed"
    assert read["turns"][0]["itemsView"] == "full"
    assert [item["type"] for item in read["items"]] == ["userMessage", "reasoning", "agentMessage"]
    assert read["items"][0]["content"] == [{"type": "text", "text": "hello", "text_elements": []}]
    assert read["items"][-1]["text"] == "reply: hello"
    assert read["thread"]["turns"] == read["turns"]

    events = server.handle(
        {
            "jsonrpc": "2.0",
            "id": 8,
            "method": "thread/events/list",
            "params": {"threadId": thread_id, "after": 0},
        }
    )["result"]["data"]
    assert [event["seq"] for event in events] == list(range(1, len(events) + 1))
    assert all(event["id"] for event in events)

    resumed = server.handle(
        {"id": 9, "method": "thread/resume", "params": {"threadId": thread_id}}
    )["result"]
    assert resumed["cursor"] == events[-1]["seq"]
    assert resumed["events"] == events
    assert resumed["pendingApprovals"] == []


def test_plan_command_updates_the_authoritative_thread_context(tmp_path: Path) -> None:
    manager = ThreadManager(ThreadStore(tmp_path / "state"))
    server = AppServer(manager)
    thread = manager.create_thread(tmp_path)

    response = server.handle(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "client/command",
            "params": {"threadId": thread.id, "command": "/plan"},
        }
    )

    assert response["result"]["handled"]
    assert manager.store.get_thread(thread.id).collaboration_mode == "plan"
    assert manager.store.start_turn(thread.id, "plan it").context["collaborationMode"] == "plan"
    assert [event.type for event in manager.store.events(thread.id) if event.type.endswith("command")] == [
        "client/command"
    ]


def test_git_diff_includes_untracked_text_files(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "new.txt").write_text("first\nsecond\n")
    manager = ThreadManager(ThreadStore(tmp_path / "state"))
    thread = manager.create_thread(tmp_path)

    result = AppServer(manager).dispatch("git/diff", {"threadId": thread.id})

    assert result["dirty"] is True
    assert {"status": "??", "path": "new.txt"} in result["files"]
    assert "+++ b/new.txt" in result["patch"]
    assert "+second" in result["patch"]


def test_rollout_ignores_only_a_truncated_final_line(tmp_path: Path) -> None:
    home = tmp_path / "state"
    store = ThreadStore(home)
    thread = store.create_thread(tmp_path)
    store.close()
    with (home / "rollouts" / f"{thread.id}.jsonl").open("a", encoding="utf-8") as file:
        file.write('{"id":')

    reopened = ThreadStore(home)
    assert reopened.get_thread(thread.id).id == thread.id
    assert json.loads((home / "rollouts" / f"{thread.id}.jsonl").read_text().splitlines()[0])["seq"] == 1


def test_codex_executor_connects_agent_loop_to_persistent_turn(tmp_path: Path) -> None:
    output = agent_message_response("final", "done")

    def factory(thread):
        return CodexAgent(
            DeterministicResponseAPIToolcallModel(outputs=[output], cost_per_call=0),
            LocalEnvironment(cwd=thread.cwd),
            workspace_root=Path(thread.cwd),
            system_template="",
            instance_template="{{ task }}",
            cost_limit=0,
        )

    manager = ThreadManager(ThreadStore(tmp_path / "state"), CodexTurnExecutor(factory))
    thread = manager.create_thread(tmp_path)

    turn = manager.start_turn(thread.id, "complete", background=False)

    assert turn.status == TurnStatus.COMPLETED
    assert turn.final_output == "done"
    assert turn.usage == {"cost": 0.0, "modelCalls": 1}
    assert [event.type for event in manager.store.events(thread.id, turn_id=turn.id)] == [
        "turn/started",
        "item/created",
        "model/call_started",
        "model/call_completed",
        "agent/checkpoint",
        "item/created",
        "turn/completed",
    ]


def test_codex_executor_persists_one_canonical_final_message(tmp_path: Path) -> None:
    output = agent_message_response("formatted", "done")
    output["extra"]["model_response"] = {
        "id": "response-1",
        "status": "completed",
        "output_items": [
            {
                "id": "canonical-final",
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": "done"}],
            }
        ],
        "usage": {},
    }

    def factory(thread):
        return CodexAgent(
            DeterministicResponseAPIToolcallModel(outputs=[output], cost_per_call=0),
            LocalEnvironment(cwd=thread.cwd),
            workspace_root=Path(thread.cwd),
            system_template="",
            instance_template="{{ task }}",
            cost_limit=0,
        )

    store = ThreadStore(tmp_path / "state")
    manager = ThreadManager(store, CodexTurnExecutor(factory, store))
    thread = manager.create_thread(tmp_path)
    manager.start_turn(thread.id, "hello", background=False)

    final_messages = [
        item
        for item in manager.read_thread(thread.id, include_items=True)["items"]
        if item["type"] == "assistant_message"
    ]
    assert [(item["id"], item["content"]) for item in final_messages] == [
        ("canonical-final", "done")
    ]


def test_codex_executor_preserves_structured_media_input(tmp_path: Path) -> None:
    image = tmp_path / "pixel.png"
    image.write_bytes(b"png")
    output = agent_message_response("final", "described")
    agents = []

    def factory(thread):
        agent = CodexAgent(
            DeterministicResponseAPIToolcallModel(outputs=[output], cost_per_call=0),
            LocalEnvironment(cwd=thread.cwd),
            workspace_root=Path(thread.cwd),
            system_template="",
            instance_template="Task: {{ task }}",
            cost_limit=0,
        )
        agents.append(agent)
        return agent

    manager = ThreadManager(ThreadStore(tmp_path / "state"), CodexTurnExecutor(factory))
    thread = manager.create_thread(tmp_path)
    user_input = [
        {"type": "text", "text": "describe", "text_elements": []},
        {"type": "localImage", "path": str(image), "detail": "high"},
    ]

    assert manager.start_turn(thread.id, user_input, background=False).final_output == "described"
    user_message = next(message for message in agents[0].messages if message.get("role") == "user")
    assert user_message["content"][0] == {"type": "text", "text": "Task: describe\n[Image: " + str(image) + "]"}
    assert user_message["content"][1]["type"] == "image_url"
    assert user_message["content"][1]["image_url"]["url"].startswith("data:image/png;base64,")
    assert user_message["content"][1]["image_url"]["detail"] == "high"
    assert manager.read_thread(thread.id, include_items=True)["items"][0]["content"] == user_input


def test_thread_status_reports_resolved_response_model_and_rejected_calls(tmp_path: Path) -> None:
    manager = ThreadManager(ThreadStore(tmp_path / "state"))
    thread = manager.create_thread(tmp_path)
    turn = manager.store.start_turn(thread.id, "inspect")
    manager.store.append_event("model/call_started", thread.id, {"attemptId": "a1"}, turn_id=turn.id)
    manager.store.append_event("model/call_failed", thread.id, {"attemptId": "a1"}, turn_id=turn.id)
    manager.store.append_event("model/call_started", thread.id, {"attemptId": "a2"}, turn_id=turn.id)
    manager.store.append_event(
        "item/model_response",
        thread.id,
        {
            "response": {
                "response_id": "resp-1",
                "status": "completed",
                "usage": {"input_tokens": 10, "output_tokens": 3},
                "raw_response": {
                    "id": "resp-1",
                    "model": "gpt-5.5",
                    "status": "completed",
                    "service_tier": "default",
                    "reasoning": {"effort": "medium"},
                    "parallel_tool_calls": True,
                },
            }
        },
        turn_id=turn.id,
    )
    manager.store.append_event("model/call_completed", thread.id, {"attemptId": "a2"}, turn_id=turn.id)
    manager.store.append_event("item/tool_started", thread.id, {"callId": "tool-1"}, turn_id=turn.id)
    manager.store.append_event(
        "item/tool_completed",
        thread.id,
        {"callId": "tool-1", "status": "failed", "isError": True},
        turn_id=turn.id,
    )
    manager.store.append_event("approval/required", thread.id, {"id": "approval-1"}, turn_id=turn.id)
    manager.store.append_event(
        "approval/resolved", thread.id, {"id": "approval-1", "decision": "deny"}, turn_id=turn.id
    )
    manager.store.finish_turn(
        turn.id,
        TurnStatus.COMPLETED,
        usage={"input_tokens": 10, "output_tokens": 3, "modelCalls": 2},
    )

    result = AppServer(manager).dispatch("thread/status", {"threadId": thread.id})

    assert result["model"]["resolved"] == "gpt-5.5"
    assert {
        key: result["model"]["response"][key]
        for key in ["id", "status", "serviceTier", "reasoning", "parallelToolCalls"]
    } == {
        "id": "resp-1",
        "status": "completed",
        "serviceTier": "default",
        "reasoning": {"effort": "medium"},
        "parallelToolCalls": True,
    }
    assert result["calls"] == {"turn": 2, "accepted": 1, "rejected": 1, "inFlight": 0, "thread": 2}
    assert result["activity"] == {
        "modelRequests": {"started": 2, "succeeded": 1, "failed": 0, "inFlight": 0},
        "protocol": {"accepted": 1, "rejected": 1},
        "tools": {"started": 1, "succeeded": 0, "failed": 1},
        "approvals": {"requested": 1, "approved": 0, "rejected": 1},
    }
    assert result["usage"] == {"input_tokens": 10, "output_tokens": 3, "modelCalls": 2}


def test_codex_executor_restores_context_from_canonical_rollout(tmp_path: Path) -> None:
    home = tmp_path / "state"
    recorded_messages = []
    submissions = iter(["first answer", "second answer"])

    class RecordingModel(DeterministicResponseAPIToolcallModel):
        def query(self, messages, **kwargs):
            recorded_messages.append(deepcopy(messages))
            return super().query(messages, **kwargs)

    def make_manager() -> ThreadManager:
        store = ThreadStore(home)

        def factory(thread):
            submission = next(submissions)
            output = agent_message_response(submission, submission)
            return CodexAgent(
                RecordingModel(outputs=[output], cost_per_call=0),
                LocalEnvironment(cwd=thread.cwd),
                workspace_root=Path(thread.cwd),
                system_template="rules",
                instance_template="{{ task }}",
                cost_limit=0,
            )

        return ThreadManager(store, CodexTurnExecutor(factory, store))

    manager = make_manager()
    thread = manager.create_thread(tmp_path)
    assert manager.start_turn(thread.id, "first question", background=False).final_output == "first answer"
    manager.store.close()

    manager = make_manager()
    assert manager.start_turn(thread.id, "second question", background=False).final_output == "second answer"

    assert "first question" in str(recorded_messages[1])
    assert "first answer" in str(recorded_messages[1])
    assert "second question" in str(recorded_messages[1])
    assert not (home / "sessions").exists()


def test_turn_only_context_reaches_one_model_turn_and_additional_context_resumes(
    tmp_path: Path,
) -> None:
    home = tmp_path / "state"
    requests = []
    responses = iter(["first answer", "second answer"])

    class RecordingModel(DeterministicResponseAPIToolcallModel):
        def query(self, messages, **kwargs):
            requests.append((deepcopy(messages), deepcopy(kwargs)))
            return super().query(messages, **kwargs)

    def make_manager() -> ThreadManager:
        store = ThreadStore(home)

        def factory(thread):
            answer = next(responses)
            return CodexAgent(
                RecordingModel(outputs=[agent_message_response(answer, answer)], cost_per_call=0),
                LocalEnvironment(cwd=thread.cwd),
                workspace_root=Path(thread.cwd),
                system_template="rules",
                instance_template="{{ task }}",
                cost_limit=0,
            )

        return ThreadManager(store, CodexTurnExecutor(factory, store))

    additional_context = {
        "automation_info": {"value": "run one", "kind": "application"},
        "browser_info": {"value": "tab one", "kind": "untrusted"},
    }
    output_schema = {
        "type": "object",
        "properties": {"answer": {"type": "string"}},
        "required": ["answer"],
        "additionalProperties": False,
    }
    manager = make_manager()
    thread = manager.create_thread(tmp_path)
    first = manager.start_turn(
        thread.id,
        "first question",
        background=False,
        context_overrides={
            "clientUserMessageId": "client-1",
            "additionalContext": additional_context,
            "responsesapiClientMetadata": {"fiber_run_id": "fiber-1"},
            "outputSchema": output_schema,
        },
    )
    assert first.context["outputSchema"] == output_schema
    user_item = next(
        event.data["item"]
        for event in manager.store.events(thread.id, turn_id=first.id)
        if event.type == "item/created" and event.data["item"]["type"] == "user_message"
    )
    assert item_to_codex(user_item)["clientId"] == "client-1"
    assert manager.store.get_thread(thread.id).additional_context == additional_context
    manager.store.close()

    manager = make_manager()
    second = manager.start_turn(
        thread.id,
        "second question",
        background=False,
        context_overrides={"additionalContext": additional_context},
    )

    first_messages, first_kwargs = requests[0]
    assert [message["role"] for message in first_messages[-3:]] == ["developer", "user", "user"]
    assert "<automation_info>run one</automation_info>" in str(first_messages[-3])
    assert "<external_browser_info>tab one</external_browser_info>" in str(first_messages[-2])
    assert first_kwargs["text"]["format"] == {
        "name": "codex_output_schema",
        "type": "json_schema",
        "strict": True,
        "schema": output_schema,
    }
    metadata = json.loads(first_kwargs["extra_headers"]["x-codex-turn-metadata"])
    assert metadata["turn_id"] == first.id
    assert metadata["thread_id"] == thread.id
    assert metadata["fiber_run_id"] == "fiber-1"
    second_messages, second_kwargs = requests[1]
    assert str(second_messages).count("<automation_info>run one</automation_info>") == 1
    assert str(second_messages).count("<external_browser_info>tab one</external_browser_info>") == 1
    assert "text" not in second_kwargs
    assert "fiber_run_id" not in json.loads(second_kwargs["extra_headers"]["x-codex-turn-metadata"])
    assert "outputSchema" not in second.context
    items = AppServer(manager).dispatch(
        "thread/read", {"threadId": thread.id, "includeItems": True}
    )["items"]
    assert next(item for item in items if item["type"] == "userMessage")["clientId"] == "client-1"


def test_agent_checkpoint_redacts_sensitive_fields(tmp_path: Path) -> None:
    agent = CodexAgent(
        DeterministicResponseAPIToolcallModel(outputs=[], cost_per_call=0),
        LocalEnvironment(cwd=str(tmp_path)),
        workspace_root=tmp_path,
        system_template="",
        instance_template="",
        cost_limit=0,
    )
    agent.messages = [{"role": "user", "content": "safe", "extra": {"api_key": "secret", "nested": {"token": "x"}}}]

    assert agent.snapshot_state()["messages"][0]["extra"] == {
        "api_key": "[REDACTED]",
        "nested": {"token": "[REDACTED]"},
    }


def test_app_server_fans_out_identical_notifications_to_multiple_clients(tmp_path: Path) -> None:
    manager = ThreadManager(ThreadStore(tmp_path / "state"), echo_executor)
    server = AppServer(manager)
    first = []
    second = []
    server.subscribe(first.append)
    unsubscribe_second = server.subscribe(second.append)

    manager.create_thread(tmp_path, name="one")
    assert first == second
    assert first[0]["method"] == "thread/started"

    unsubscribe_second()
    manager.create_thread(tmp_path, name="two")
    assert len(first) == 2
    assert len(second) == 1


def test_app_server_exposes_codex_notifications_not_persistence_events(tmp_path: Path) -> None:
    manager = ThreadManager(ThreadStore(tmp_path / "state"))
    server = AppServer(manager)
    messages = []
    server.subscribe(messages.append)

    thread = manager.create_thread(tmp_path, name="wire")
    turn = manager.start_turn(thread.id, [{"type": "text", "text": "hello"}])

    assert [message["method"] for message in messages] == [
        "thread/started",
        "turn/started",
        "item/started",
        "item/completed",
    ]
    assert messages[0]["params"]["thread"]["status"] == {"type": "idle"}
    assert messages[1]["params"] == {
        "threadId": thread.id,
        "turn": {
            "id": turn.id,
            "items": [],
            "itemsView": "notLoaded",
            "status": "inProgress",
            "error": None,
            "startedAt": turn.started_at,
            "completedAt": None,
            "durationMs": None,
        },
    }
    assert messages[2]["params"]["item"] == {
        "type": "userMessage",
        "id": messages[2]["params"]["item"]["id"],
        "clientId": None,
        "content": [{"type": "text", "text": "hello", "text_elements": []}],
    }
    assert not {"id", "seq", "type", "timestamp", "data", "thread_id", "turn_id"} & messages[2]["params"].keys()
    for message in messages:
        validate_server_notification_params(message["method"], message["params"])


def test_apply_patch_is_a_file_change_and_internal_events_are_not_broadcast(tmp_path: Path) -> None:
    manager = ThreadManager(ThreadStore(tmp_path / "state"))
    server = AppServer(manager)
    messages = []
    server.subscribe(messages.append)
    thread = manager.create_thread(tmp_path)
    turn = manager.store.start_turn(thread.id, "patch")
    messages.clear()
    manager.store.append_event("model/call_started", thread.id, {"attemptId": "one"}, turn_id=turn.id)
    manager.store.append_event(
        "item/tool_started",
        thread.id,
        {
            "callId": "call",
            "itemId": "patch-item",
            "name": "apply_patch",
            "changes": [{"path": "a.py", "kind": {"type": "update", "move_path": None}, "diff": ""}],
            "argumentKeys": ["patch"],
            "inputPreview": "patch a.py",
            "sideEffecting": True,
        },
        turn_id=turn.id,
    )
    manager.store.append_event(
        "item/tool_completed",
        thread.id,
        {
            "callId": "call",
            "itemId": "patch-item",
            "name": "apply_patch",
            "status": "completed",
            "isError": False,
            "output": "Done!",
        },
        turn_id=turn.id,
    )

    assert [message["method"] for message in messages] == ["item/started", "item/completed"]
    assert [message["params"]["item"] for message in messages] == [
        {
            "type": "fileChange",
            "id": "patch-item",
            "changes": [{"path": "a.py", "kind": {"type": "update", "move_path": None}, "diff": ""}],
            "status": status,
        }
        for status in ("inProgress", "completed")
    ]


def test_app_server_connection_capabilities_are_isolated(tmp_path: Path) -> None:
    manager = ThreadManager(ThreadStore(tmp_path / "state"), echo_executor)
    server = AppServer(manager)
    quiet = server.connect()
    verbose = server.connect()
    quiet_messages = []
    verbose_messages = []
    quiet.subscribe(quiet_messages.append)
    verbose.subscribe(verbose_messages.append)

    assert quiet.handle({"id": 0, "method": "thread/list", "params": {}})["error"] == {
        "code": -32600,
        "message": "Not initialized",
    }
    initialize = {
        "id": 1,
        "method": "initialize",
        "params": {
            "clientInfo": {"name": "quiet", "title": None, "version": "1"},
            "capabilities": {
                "experimentalApi": False,
                "requestAttestation": False,
                "optOutNotificationMethods": ["thread/started"],
            },
        },
    }
    assert quiet.handle(initialize)["result"]["protocolVersion"] == "2.0"
    assert quiet.handle(initialize)["error"] == {"code": -32600, "message": "Already initialized"}

    manager.create_thread(tmp_path, name="before initialized")
    assert quiet_messages == []
    assert verbose_messages == []

    verbose.handle(
        {
            "id": 1,
            "method": "initialize",
            "params": {
                "clientInfo": {"name": "verbose", "title": None, "version": "1"},
                "capabilities": {"experimentalApi": False, "requestAttestation": False},
            },
        }
    )
    quiet.handle({"method": "initialized", "params": {}})
    verbose.handle({"method": "initialized", "params": {}})

    manager.create_thread(tmp_path)

    assert quiet.initialized is True
    assert verbose.initialized is True
    assert server.initialized is False
    assert quiet.client_info["name"] == "quiet"
    assert quiet_messages == []
    assert [message["method"] for message in verbose_messages] == ["thread/started"]


def test_approval_broker_persists_request_details_comments_and_cancellation(tmp_path: Path) -> None:
    manager = ThreadManager(ThreadStore(tmp_path / "state"))
    broker = ApprovalBroker()
    broker.manager = manager
    manager.approvals = broker
    thread = manager.create_thread(tmp_path)
    turn = manager.store.start_turn(thread.id, "approval")
    tool = FunctionTool("shell", "Run shell.", object_schema({}, []), "execute", lambda arguments, context: "")
    grants = []

    worker = threading.Thread(
        target=lambda: grants.append(
            broker.request(thread.id, ToolCall("call-1", "shell", {"command": "pytest -q"}), tool)
        )
    )
    worker.start()
    for _ in range(20):
        if broker.pending(thread.id):
            break
        threading.Event().wait(0.05)

    server = AppServer(manager)
    listed = server.dispatch("thread/list", {"archived": False})["data"]
    assert listed[0]["status"] == {"type": "active", "activeFlags": ["waitingForApproval"]}
    assert server.dispatch("approval/list", {"threadId": thread.id})["data"][0] == {
        "id": broker.pending(thread.id)[0]["id"],
        "threadId": thread.id,
        "callId": "call-1",
        "tool": "shell",
        "argumentKeys": ["command"],
        "commands": ["pytest -q"],
    }
    request_id = broker.pending(thread.id)[0]["id"]
    resolved = server.handle(
        {
            "id": 1,
            "method": "approval/resolve",
            "params": {
                "threadId": thread.id,
                "requestId": request_id,
                "decision": "reject",
                "scope": "once",
                "comment": "unsafe command",
            },
        }
    )["result"]
    worker.join(1)

    assert (grants[0].approved, resolved["comment"]) == (False, "unsafe command")
    assert manager.store.events(thread.id)[-1].data == {
        "id": request_id,
        "decision": "reject",
        "scope": "once",
        "comment": "unsafe command",
    }

    cancelled = threading.Thread(
        target=lambda: grants.append(
            broker.request(thread.id, ToolCall("call-2", "shell", {"command": "git push"}), tool)
        )
    )
    cancelled.start()
    for _ in range(20):
        if broker.pending(thread.id):
            break
        threading.Event().wait(0.05)
    broker.cancel_thread(thread.id)
    cancelled.join(1)

    assert grants[-1].approved is False
    assert manager.store.events(thread.id)[-1].data["comment"] == "Cancelled with thread"
    manager.store.finish_turn(turn.id, TurnStatus.INTERRUPTED, error="Cancelled")


def test_turn_steering_reaches_the_next_model_boundary(tmp_path: Path) -> None:
    tool_started = threading.Event()
    release_tool = threading.Event()
    recorded_requests = []
    outputs = [
        {
            "object": "response",
            "output": [{"type": "function_call", "call_id": "wait", "name": "wait", "arguments": "{}"}],
            "extra": {"actions": [{"tool_name": "wait", "arguments": {}, "tool_call_id": "wait"}], "cost": 0},
        },
        agent_message_response("done", "steered"),
    ]

    class RecordingModel(DeterministicResponseAPIToolcallModel):
        def query(self, messages, **kwargs):
            recorded_requests.append((deepcopy(messages), deepcopy(kwargs)))
            return super().query(messages, **kwargs)

    def wait_tool(arguments, context):
        tool_started.set()
        release_tool.wait(2)
        return "released"

    def factory(thread):
        return CodexAgent(
            RecordingModel(outputs=outputs, cost_per_call=0),
            LocalEnvironment(cwd=thread.cwd),
            workspace_root=Path(thread.cwd),
            tools=[FunctionTool("wait", "Wait for steering.", object_schema({}, []), "read", wait_tool)],
            system_template="",
            instance_template="{{ task }}",
            cost_limit=0,
        )

    store = ThreadStore(tmp_path / "state")
    manager = ThreadManager(store, CodexTurnExecutor(factory, store))
    thread = manager.create_thread(tmp_path)
    turn = manager.start_turn(
        thread.id,
        "start",
        context_overrides={
            "responsesapiClientMetadata": {"fiber_run_id": "fiber-start"},
            "additionalContext": {
                "browser_info": {"value": "old tab", "kind": "untrusted"}
            },
        },
    )
    assert tool_started.wait(1)

    with pytest.raises(ValueError, match="expected active turn id `stale-turn`"):
        manager.steer_turn(thread.id, "stale", expected_turn_id="stale-turn")
    assert manager.steer_turn(
        thread.id,
        [{"type": "text", "text": "use the new direction", "text_elements": []}],
        expected_turn_id=turn.id,
        client_user_message_id="client-steer",
        responses_metadata={"fiber_run_id": "fiber-steer"},
        additional_context={
            "automation_info": {"value": "run two", "kind": "application"}
        },
    ) == turn.id
    release_tool.set()

    assert manager.wait_turn(turn.id, 2).final_output == "steered"
    messages, kwargs = recorded_requests[1]
    assert "<automation_info>run two</automation_info>" in str(messages)
    assert str(messages).index("<automation_info>run two</automation_info>") < str(messages).index(
        "use the new direction"
    )
    metadata = json.loads(kwargs["extra_headers"]["x-codex-turn-metadata"])
    assert metadata["fiber_run_id"] == "fiber-steer"
    assert metadata["turn_id"] == turn.id
    assert manager.store.get_thread(thread.id).additional_context == {
        "automation_info": {"value": "run two", "kind": "application"}
    }
    steer_item = next(
        event.data["item"]
        for event in manager.store.events(thread.id, turn_id=turn.id)
        if event.data.get("item", {}).get("steer")
    )
    assert item_to_codex(steer_item)["clientId"] == "client-steer"


def test_only_regular_turns_can_be_steered(tmp_path: Path) -> None:
    manager = ThreadManager(ThreadStore(tmp_path / "state"))
    thread = manager.create_thread(tmp_path)

    for kind, message in (
        (TurnKind.REVIEW, "cannot steer a review turn"),
        (TurnKind.COMPACT, "cannot steer a compact turn"),
    ):
        turn = manager.store.start_turn(thread.id, "work" if kind == TurnKind.REVIEW else None, kind=kind)
        with pytest.raises(ValueError, match=message):
            manager.steer_turn(thread.id, "direction", expected_turn_id=turn.id)
        assert manager.store.get_turn(turn.id).kind == kind
        manager.interrupt_turn(thread.id, turn.id)


def test_steer_rejects_empty_target_and_input(tmp_path: Path) -> None:
    manager = ThreadManager(ThreadStore(tmp_path / "state"))
    thread = manager.create_thread(tmp_path)
    turn = manager.store.start_turn(thread.id, "work")

    with pytest.raises(ValueError, match="expectedTurnId must not be empty"):
        manager.steer_turn(thread.id, "direction", expected_turn_id="")
    with pytest.raises(ValueError, match="Turn input must be a non-empty UserInput array"):
        manager.steer_turn(thread.id, [], expected_turn_id=turn.id)

    assert [event for event in manager.store.events(thread.id) if event.data.get("item", {}).get("steer")] == []


def test_review_start_runs_an_inline_nonsteerable_turn(tmp_path: Path) -> None:
    started = threading.Event()
    release = threading.Event()
    model_inputs = []

    def executor(thread, turn, user_input, emit, cancelled):
        model_inputs.append(user_input_text(user_input))
        started.set()
        release.wait(2)
        return TurnOutcome("reviewed")

    manager = ThreadManager(ThreadStore(tmp_path / "state"), executor)
    thread = manager.create_thread(tmp_path)
    turn, review_thread_id = manager.start_review(thread.id)
    assert started.wait(1)
    assert review_thread_id == thread.id
    assert turn.kind == TurnKind.REVIEW
    assert user_input_text(manager.store.events(thread.id)[2].data["item"]["content"]) == "Review uncommitted changes"
    assert "Do not modify files" in model_inputs[0]
    with pytest.raises(ValueError, match="cannot steer a review turn"):
        manager.steer_turn(thread.id, "direction", expected_turn_id=turn.id)
    release.set()
    assert manager.wait_turn(turn.id, 2).status == TurnStatus.COMPLETED


def test_detached_review_returns_its_child_turn(tmp_path: Path) -> None:
    release = threading.Event()

    def executor(thread, turn, user_input, emit, cancelled):
        release.wait(2)
        return TurnOutcome("reviewed")

    manager = ThreadManager(ThreadStore(tmp_path / "state"), executor)
    thread = manager.create_thread(tmp_path)
    turn, review_thread_id = manager.start_review(
        thread.id,
        {"type": "baseBranch", "branch": "main"},
        "detached",
    )
    review = manager.store.get_thread(review_thread_id)
    assert review.parent_thread_id == thread.id
    assert review.git_info["role"] == "reviewer"
    assert turn.thread_id == review.id and turn.kind == TurnKind.REVIEW
    release.set()
    assert manager.wait_turn(turn.id, 2).status == TurnStatus.COMPLETED


def test_inline_review_uses_a_read_only_agent_and_emits_findings(tmp_path: Path) -> None:
    profiles = []

    def factory(thread):
        profiles.append(thread.permission_profile)
        return CodexAgent(
            DeterministicResponseAPIToolcallModel(
                outputs=[
                    agent_message_response(
                        "review",
                        '[{"title":"Bug","body":"Broken","file":"a.py","start":1,"priority":1}]',
                    )
                ],
                cost_per_call=0,
            ),
            LocalEnvironment(cwd=thread.cwd),
            workspace_root=Path(thread.cwd),
            tools=[],
            system_template="",
            instance_template="{{ task }}",
            cost_limit=0,
        )

    store = ThreadStore(tmp_path / "state")
    manager = ThreadManager(store, CodexTurnExecutor(factory, store))
    thread = manager.create_thread(tmp_path, permission_profile="workspace-write")
    turn, _ = manager.start_review(thread.id)

    assert manager.wait_turn(turn.id, 2).status == TurnStatus.COMPLETED
    assert profiles == ["read-only"]
    finding = next(
        event.data["item"]
        for event in manager.store.events(thread.id, turn_id=turn.id)
        if event.data.get("item", {}).get("type") == "review_finding"
    )
    assert finding["id"] and finding["title"] == "Bug" and finding["file"] == "a.py"
    assert item_to_codex(finding) == {
        "type": "reviewFinding",
        "id": finding["id"],
        "title": "Bug",
        "body": "Broken",
        "file": "a.py",
        "start": 1,
        "end": None,
        "priority": 1,
    }


def test_client_state_projects_review_findings_and_calculates_command_duration() -> None:
    state = ThreadViewState()
    command = {
        "type": "commandExecution",
        "id": "command-1",
        "command": "pytest",
        "cwd": "/workspace",
        "processId": None,
        "source": "agent",
        "status": "inProgress",
        "commandActions": [],
        "aggregatedOutput": None,
        "exitCode": None,
        "durationMs": None,
    }
    state.apply_notification("item/started", {"item": command, "turnId": "turn-1", "startedAtMs": 1000})
    state.apply_notification(
        "item/completed",
        {
            "item": command | {"status": "completed", "aggregatedOutput": "ok", "exitCode": 0},
            "turnId": "turn-1",
            "completedAtMs": 2500,
        },
    )
    state.apply_notification(
        "item/completed",
        {
            "item": {
                "type": "reviewFinding",
                "id": "finding-1",
                "title": "Bug",
                "body": "Broken",
                "file": "a.py",
                "start": 4,
                "end": 5,
                "priority": 0,
            },
            "turnId": "turn-1",
            "completedAtMs": 2600,
        },
    )

    assert state.items["command-1"].metadata["durationMs"] == 1500
    assert state.items["finding-1"].type == "review_finding"
    assert state.items["finding-1"].metadata == {
        "title": "Bug",
        "body": "Broken",
        "file": "a.py",
        "start": 4,
        "end": 5,
        "priority": 0,
        "turnId": "turn-1",
        "completedAtMs": 2600,
    }


def test_non_loopback_websocket_requires_token(tmp_path: Path) -> None:
    server = AppServer(ThreadManager(ThreadStore(tmp_path / "state"), echo_executor))

    with pytest.raises(ValueError, match="bearer token"):
        asyncio.run(server.serve_websocket("0.0.0.0", 8765))
