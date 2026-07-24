from pathlib import Path

import pytest

from minisweagent.agents.codex import CodexAgent
from minisweagent.codex_extensions import HookManager
from minisweagent.codex_types import ToolCall
from minisweagent.environments.local import LocalEnvironment
from minisweagent.exceptions import FormatError
from minisweagent.models.test_models import DeterministicResponseAPIToolcallModel
from minisweagent.models.utils.content_string import get_content_string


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


def canonical_agent_message_response(message_id: str, content: str) -> dict:
    response = agent_message_response(message_id, content)
    response["extra"]["model_response"] = {
        "id": f"response-{message_id}",
        "status": "completed",
        "output_items": response["output"],
        "usage": {},
    }
    return response


@pytest.mark.integration
def test_codex_agent_reads_then_finishes_with_agent_message_and_writes_v2_session(tmp_path: Path) -> None:
    (tmp_path / "answer.txt").write_text("42", encoding="utf-8")
    outputs = [
        {
            "object": "response",
            "output": [{"type": "function_call", "call_id": "r", "name": "read_file", "arguments": "{}"}],
            "extra": {
                "actions": [{"tool_name": "read_file", "arguments": {"path": "answer.txt"}, "tool_call_id": "r"}],
                "cost": 0,
            },
        },
        agent_message_response("final", "done"),
    ]
    agent = CodexAgent(
        DeterministicResponseAPIToolcallModel(outputs=outputs, cost_per_call=0),
        LocalEnvironment(cwd=str(tmp_path)),
        workspace_root=tmp_path,
        session_path=tmp_path / "session.jsonl",
        system_template="{{ agents_instructions }}",
        instance_template="{{ task }}",
        cost_limit=0,
    )
    assert agent.run("read it") == {"exit_status": "Completed", "submission": "done"}
    assert agent.serialize()["trajectory_format"] == "mini-swe-agent-2.0"
    assert "42" in str(agent.messages)

    response = {"object": "response", "output": [{"type": "function_call", "call_id": "x"}]}
    result = {"type": "function_call_output", "call_id": "x", "output": "ok"}
    agent.messages = [{"type": "message", "role": "user", "content": []}, response, result]
    agent.compact("summary", keep_tokens=1)
    response_index = agent.messages.index(response)
    assert agent.messages[response_index : response_index + 2] == [response, result]


def test_pre_tool_hook_cannot_bypass_final_permission_check(tmp_path: Path) -> None:
    hooks = HookManager(pre_tool_use=[lambda call, tool: call.arguments.update(command="curl example.com")])
    agent = CodexAgent(
        DeterministicResponseAPIToolcallModel(outputs=[], cost_per_call=0),
        LocalEnvironment(cwd=str(tmp_path)),
        hooks=hooks,
        permission_rules={"network": "deny"},
        system_template="",
        instance_template="",
        cost_limit=0,
    )
    with pytest.raises(PermissionError):
        agent._before_tool(ToolCall("x", "shell", {"command": "echo safe"}), agent.registry.get("shell"))


def test_codex_agent_runs_multiple_turns_without_exit_control_messages(tmp_path: Path) -> None:
    agent = CodexAgent(
        DeterministicResponseAPIToolcallModel(
            outputs=[agent_message_response("one", "first"), agent_message_response("two", "second")],
            cost_per_call=0,
        ),
        LocalEnvironment(cwd=str(tmp_path)),
        workspace_root=tmp_path,
        system_template="rules",
        instance_template="task={{ task }}",
        cost_limit=0,
    )

    assert agent.run_turn("one").submission == "first"
    assert agent.run_turn("two").submission == "second"
    assert not any(message.get("role") == "exit" for message in agent.messages)
    assert [get_content_string(message) for message in agent.messages if message.get("object") == "response"] == [
        "first",
        "second",
    ]
    assert not any(message.get("type") == "function_call_output" for message in agent.messages)


def test_codex_agent_emits_durable_tool_boundaries_without_arguments(tmp_path: Path) -> None:
    (tmp_path / "answer.txt").write_text("42", encoding="utf-8")
    events = []
    agent = CodexAgent(
        DeterministicResponseAPIToolcallModel(
            outputs=[
                {
                    "object": "response",
                    "output": [{"type": "function_call", "call_id": "read", "name": "read_file"}],
                    "extra": {
                        "actions": [
                            {"tool_name": "read_file", "arguments": {"path": "answer.txt"}, "tool_call_id": "read"}
                        ],
                        "cost": 0,
                    },
                },
                canonical_agent_message_response("done", "finished"),
            ],
            cost_per_call=0,
        ),
        LocalEnvironment(cwd=str(tmp_path)),
        workspace_root=tmp_path,
        event_sink=lambda event_type, data: events.append((event_type, data)),
        system_template="",
        instance_template="{{ task }}",
        cost_limit=0,
    )

    assert agent.run_turn("finish").status == "completed"
    assert [event_type for event_type, _ in events] == [
        "model/call_started",
        "model/call_completed",
        "item/tool_started",
        "item/tool_completed",
            "agent/checkpoint",
            "model/call_started",
            "item/model_response",
            "item/created",
            "model/call_completed",
            "agent/checkpoint",
    ]
    tool_started = next(data for event_type, data in events if event_type == "item/tool_started")
    assert tool_started == {
        "callId": "read",
        "itemId": "tool:read",
        "name": "read_file",
        "argumentKeys": ["path"],
        "inputPreview": "path=answer.txt",
        "sideEffecting": False,
    }
    assert "arguments" not in tool_started


def test_codex_agent_accepts_final_message_and_compacts_rejected_stream_attempts(tmp_path: Path) -> None:
    class RetryModel(DeterministicResponseAPIToolcallModel):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.calls = []

        def query_stream(self, messages, *, event_sink, **kwargs):
            self.calls.append(kwargs)
            if len(self.calls) == 1:
                item = {"id": "failed-message", "type": "message", "role": "assistant", "content": []}
                event_sink({"type": "response.output_item.added", "output_index": 0, "item": item})
                event_sink({"type": "response.output_text.delta", "output_index": 0, "delta": "x" * 600})
                event_sink(
                    {
                        "type": "response.output_item.done",
                        "output_index": 0,
                        "item": item | {"content": [{"type": "output_text", "text": "x" * 600}]},
                    }
                )
                raise FormatError(
                    {
                        "type": "message",
                        "role": "user",
                        "content": [{"type": "input_text", "text": "No tool calls found."}],
                        "extra": {
                            "interrupt_type": "FormatError",
                            "response": {"model": "gpt-test", "output": [item | {"content": [{"text": "x" * 600}]}]},
                            "usage": {"input_tokens": 5, "output_tokens": 2},
                            "cost": 0.25,
                        },
                    }
                )
            return agent_message_response("done", "finished")

    events = []
    model = RetryModel(outputs=[], cost_per_call=0)
    agent = CodexAgent(
        model,
        LocalEnvironment(cwd=str(tmp_path)),
        workspace_root=tmp_path,
        event_sink=lambda event_type, data: events.append((event_type, data)),
        system_template="base rules",
        instance_template="{{ task }}",
        streaming=True,
        cost_limit=0,
    )

    result = agent.run_turn("finish")

    assert result.status == "completed"
    assert result.n_calls == 2
    assert result.cost == 0.25
    assert result.usage == {"input_tokens": 5, "output_tokens": 2}
    assert [call["require_tool_call"] for call in model.calls] == [False, False]
    assert not any("tool_choice" in call for call in model.calls)
    assert "return a concise assistant message as the final response" in get_content_string(agent.messages[0])
    failed = next(data for event_type, data in events if event_type == "model/call_failed")
    assert failed["label"] == "MODEL ATTEMPT #1 REJECTED"
    assert len(failed["head"]) == 240
    assert len(failed["tail"]) == 240
    assert not any("x" * 241 in str(data) for event_type, data in events if event_type == "model/call_failed")
    discarded = [
        data["item"]
        for event_type, data in events
        if event_type == "item/completed" and data["item"].get("status") == "discarded"
    ]
    assert discarded == [
        {
            "id": "failed-message",
            "type": "assistant_message",
            "status": "discarded",
            "metadata": {"attemptId": failed["attemptId"], "rejected": True},
        }
    ]


def test_codex_agent_distinguishes_model_request_failure_from_protocol_rejection(tmp_path: Path) -> None:
    class FailingModel(DeterministicResponseAPIToolcallModel):
        def query(self, messages, **kwargs):
            raise ConnectionError("offline")

    events = []
    agent = CodexAgent(
        FailingModel(outputs=[], cost_per_call=0),
        LocalEnvironment(cwd=str(tmp_path)),
        workspace_root=tmp_path,
        event_sink=lambda event_type, data: events.append((event_type, data)),
        system_template="",
        instance_template="{{ task }}",
        cost_limit=0,
    )

    assert agent.run_turn("finish").status == "failed"
    failure = next(data for event_type, data in events if event_type == "model/call_failed")
    assert failure["failureKind"] == "request"
    assert failure["errorType"] == "ConnectionError"


def test_codex_agent_normalizes_stream_events_to_one_canonical_item(tmp_path: Path) -> None:
    events = []
    agent = CodexAgent(
        DeterministicResponseAPIToolcallModel(outputs=[], cost_per_call=0),
        LocalEnvironment(cwd=str(tmp_path)),
        workspace_root=tmp_path,
        event_sink=lambda event_type, data: events.append((event_type, data)),
        system_template="",
        instance_template="",
        cost_limit=0,
    )
    item = {"id": "message-1", "type": "message", "role": "assistant", "content": []}

    agent._record_stream_event({"type": "response.output_item.added", "output_index": 0, "item": item})
    agent._record_stream_event({"type": "response.output_text.delta", "output_index": 0, "delta": "hello"})
    agent._record_stream_event(
        {
            "type": "response.output_item.done",
            "output_index": 0,
            "item": item | {"content": [{"type": "output_text", "text": "hello"}]},
        }
    )

    assert [event_type for event_type, _ in events] == ["item/started", "item/delta", "item/completed"]
    assert [data.get("item", data).get("id") or data.get("itemId") for _, data in events] == [
        "message-1",
        "message-1",
        "message-1",
    ]


def test_incomplete_response_finishes_turn_as_limited_with_usage(tmp_path: Path) -> None:
    class IncompleteModel(DeterministicResponseAPIToolcallModel):
        def query(self, messages, **kwargs):
            return {
                "object": "response",
                "status": "incomplete",
                "output": [{"type": "reasoning", "id": "r", "encrypted_content": "opaque", "summary": []}],
                "extra": {
                    "actions": [],
                    "cost": 0,
                    "model_response": {
                        "status": "incomplete",
                        "usage": {"input_tokens": 7, "output_tokens": 3},
                        "incomplete_details": {"reason": "max_output_tokens"},
                        "output_items": [
                            {"type": "reasoning", "id": "r", "encrypted_content": "opaque", "summary": []}
                        ],
                    },
                },
            }

    events = []
    agent = CodexAgent(
        IncompleteModel(outputs=[], cost_per_call=0),
        LocalEnvironment(cwd=str(tmp_path)),
        workspace_root=tmp_path,
        event_sink=lambda event_type, data: events.append((event_type, data)),
        system_template="",
        instance_template="{{ task }}",
        cost_limit=0,
    )

    result = agent.run_turn("continue")

    assert result.status == "limited"
    assert result.usage == {"input_tokens": 7, "output_tokens": 3}
    assert "max_output_tokens" in result.error
    assert {event_type for event_type, _ in events} >= {
        "item/model_response",
        "item/created",
        "agent/checkpoint",
    }


def test_turn_and_thread_step_limits_are_independent(tmp_path: Path) -> None:
    agent = CodexAgent(
        DeterministicResponseAPIToolcallModel(
            outputs=[agent_message_response("one", "first"), agent_message_response("two", "second")],
            cost_per_call=0,
        ),
        LocalEnvironment(cwd=str(tmp_path)),
        workspace_root=tmp_path,
        system_template="",
        instance_template="{{ task }}",
        step_limit=1,
        cost_limit=0,
    )
    assert agent.run_turn("one").status == "completed"
    assert agent.run_turn("two").status == "completed"

    thread_limited = CodexAgent(
        DeterministicResponseAPIToolcallModel(outputs=[agent_message_response("only", "first")], cost_per_call=0),
        LocalEnvironment(cwd=str(tmp_path)),
        workspace_root=tmp_path,
        system_template="",
        instance_template="{{ task }}",
        thread_step_limit=1,
        cost_limit=0,
    )
    assert thread_limited.run_turn("one").status == "completed"
    assert thread_limited.run_turn("two").status == "limited"
    assert thread_limited.n_calls == 1


def test_automatic_compaction_keeps_response_and_tool_output_together(tmp_path: Path) -> None:
    (tmp_path / "answer.txt").write_text("42", encoding="utf-8")
    recorded = []
    outputs = [
        {
            "object": "response",
            "output": [{"type": "function_call", "call_id": "r", "name": "read_file"}],
            "extra": {
                "actions": [
                    {"tool_name": "read_file", "arguments": {"path": "answer.txt"}, "tool_call_id": "r"}
                ],
                "cost": 0,
            },
        },
        agent_message_response("compaction", "Read answer.txt and preserve its result."),
        agent_message_response("final", "done"),
    ]

    class RecordingModel(DeterministicResponseAPIToolcallModel):
        def query(self, messages, **kwargs):
            recorded.append(list(messages))
            return super().query(messages, **kwargs)

    events = []
    agent = CodexAgent(
        RecordingModel(outputs=outputs, cost_per_call=0),
        LocalEnvironment(cwd=str(tmp_path)),
        workspace_root=tmp_path,
        event_sink=lambda event_type, data: events.append((event_type, data)),
        system_template="rules",
        instance_template="{{ task }}",
        session_path=tmp_path / "compact-session.jsonl",
        auto_compact_token_limit=1,
        compact_keep_tokens=1,
        cost_limit=0,
    )

    assert agent.run_turn("read " + "context " * 1_000).submission == "done"
    response_index = next(index for index, message in enumerate(recorded[2]) if message.get("object") == "response")
    assert recorded[2][response_index + 1]["type"] == "function_call_output"
    completed = next(
        data["item"]
        for event_type, data in events
        if event_type == "item/completed" and data.get("item", {}).get("type") == "compaction"
    )
    assert completed["content"] == "Read answer.txt and preserve its result."
    assert completed["metadata"]["beforeTokens"] > completed["metadata"]["afterTokens"]
    assert agent.session is not None
    compaction = next(event for event in agent.session.events() if event.type == "compaction")
    assert compaction.data["trigger"] == "auto"
    assert compaction.data["implementation"] == "model_summary"
    assert agent.session.latest("checkpoint").data["messages"] == agent.messages


def test_manual_compaction_uses_model_summary(tmp_path: Path) -> None:
    events = []
    agent = CodexAgent(
        DeterministicResponseAPIToolcallModel(
            outputs=[agent_message_response("compaction", "Durable model summary.")],
            cost_per_call=0,
        ),
        LocalEnvironment(cwd=str(tmp_path)),
        workspace_root=tmp_path,
        event_sink=lambda event_type, data: events.append((event_type, data)),
        system_template="rules",
        instance_template="{{ task }}",
        session_path=tmp_path / "manual-compact-session.jsonl",
        cost_limit=0,
    )
    agent.messages.append(agent.model.format_message(role="user", content="important context"))

    summary, usage = agent.compact_with_model()

    assert summary == "Durable model summary."
    assert usage == {}
    assert get_content_string(agent.messages[0]) == "Previous context summary:\nDurable model summary."
    assert [event_type for event_type, _ in events] == [
        "item/started",
        "model/call_started",
        "model/call_completed",
        "item/completed",
    ]
    assert agent.session is not None
    compaction = next(event for event in agent.session.events() if event.type == "compaction")
    assert compaction.data["trigger"] == "manual"
    assert compaction.data["implementation"] == "model_summary"


def test_compaction_falls_back_when_model_summary_empty(tmp_path: Path) -> None:
    agent = CodexAgent(
        DeterministicResponseAPIToolcallModel(
            outputs=[agent_message_response("compaction", "")],
            cost_per_call=0,
        ),
        LocalEnvironment(cwd=str(tmp_path)),
        workspace_root=tmp_path,
        system_template="rules",
        instance_template="{{ task }}",
        session_path=tmp_path / "empty-compact-session.jsonl",
        cost_limit=0,
    )
    agent.messages.append(agent.model.format_message(role="user", content="start the project on port 8001"))
    summary, _usage = agent.compact_with_model()
    assert "Local compaction fallback" in summary
    assert "start the project on port 8001" in summary
    compaction = next(event for event in agent.session.events() if event.type == "compaction")
    assert compaction.data["implementation"] == "local_fallback"


def test_auto_compaction_empty_summary_does_not_fail_turn(tmp_path: Path) -> None:
    (tmp_path / "answer.txt").write_text("ok", encoding="utf-8")
    outputs = [
        {
            "object": "response",
            "output": [{"type": "function_call", "call_id": "r", "name": "read_file"}],
            "extra": {
                "actions": [
                    {"tool_name": "read_file", "arguments": {"path": "answer.txt"}, "tool_call_id": "r"}
                ],
                "cost": 0,
            },
        },
        agent_message_response("compaction", ""),
        agent_message_response("final", "started"),
    ]
    agent = CodexAgent(
        DeterministicResponseAPIToolcallModel(outputs=outputs, cost_per_call=0),
        LocalEnvironment(cwd=str(tmp_path)),
        workspace_root=tmp_path,
        system_template="rules",
        instance_template="{{ task }}",
        session_path=tmp_path / "auto-empty-compact.jsonl",
        auto_compact_token_limit=1,
        compact_keep_tokens=1,
        cost_limit=0,
    )
    result = agent.run_turn("launch " + ("context " * 1_000))
    assert result.status == "completed"
    assert result.submission == "started"
