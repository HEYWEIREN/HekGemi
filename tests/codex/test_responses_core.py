import json

import pytest
from pydantic import ValidationError

from minisweagent.codex_types import ResponsesCapabilities
from minisweagent.exceptions import FormatError
from minisweagent.models import get_model_class
from minisweagent.models.litellm_response_model import LitellmResponseModel
from minisweagent.models.utils.actions_toolcall_response import parse_toolcall_actions_response
from minisweagent.responses_stream import ResponsesStreamAssembler

FORMAT_ERROR = "{{ error }}"


class RecordingResponseModel(LitellmResponseModel):
    def _query(self, messages, *, tools=None, **kwargs):
        self.recorded_request = {"input": messages, "tools": tools, **kwargs}
        return {}


def test_response_parser_preserves_parallel_tool_calls() -> None:
    output = [
        {"type": "reasoning", "id": "rs_1", "summary": []},
        {"type": "function_call", "call_id": "a", "name": "read_file", "arguments": '{"path":"a.py"}'},
        {"type": "function_call", "call_id": "b", "name": "git_status", "arguments": "{}"},
    ]
    assert parse_toolcall_actions_response(
        output, format_error_template=FORMAT_ERROR, allowed_tools={"read_file", "git_status"}
    ) == [
        {"tool_name": "read_file", "arguments": {"path": "a.py"}, "tool_call_id": "a"},
        {"tool_name": "git_status", "arguments": {}, "tool_call_id": "b"},
    ]


def test_response_parser_allows_native_agent_message_without_tool_call() -> None:
    assert parse_toolcall_actions_response(
        [
            {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": "done"}],
            }
        ],
        format_error_template=FORMAT_ERROR,
        allowed_tools={"read_file"},
        require_tool_call=False,
    ) == []


@pytest.mark.parametrize(
    ("arguments", "error"),
    [
        ("[]", "object"),
        ("{", "parsing"),
    ],
)
def test_response_parser_rejects_invalid_arguments(arguments: str, error: str) -> None:
    with pytest.raises(FormatError) as exception:
        parse_toolcall_actions_response(
            [{"type": "function_call", "call_id": "a", "name": "read_file", "arguments": arguments}],
            format_error_template=FORMAT_ERROR,
            allowed_tools={"read_file"},
        )
    assert error in exception.value.messages[0]["content"][0]["text"]


def test_stateless_history_replays_reasoning_and_tool_pairs() -> None:
    model = LitellmResponseModel(model_name="test/model")
    messages = [
        {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "x"}]},
        {
            "object": "response",
            "output": [
                {"type": "reasoning", "id": "rs_1", "summary": [], "status": None},
                {
                    "type": "function_call",
                    "call_id": "a",
                    "name": "read_file",
                    "arguments": "{}",
                    "status": "completed",
                    "caller": None,
                    "namespace": None,
                },
            ],
            "extra": {"cost": 0},
        },
        {"type": "function_call_output", "call_id": "a", "output": "ok", "extra": {"returncode": 0}},
    ]
    assert model._prepare_messages_for_api(messages) == [
        messages[0],
        {"type": "reasoning", "id": "rs_1", "summary": []},
        {"type": "function_call", "call_id": "a", "name": "read_file", "arguments": "{}"},
        {"type": "function_call_output", "call_id": "a", "output": "ok"},
    ]


def test_stateless_history_repairs_legacy_submit_without_tool_output() -> None:
    model = LitellmResponseModel(model_name="test/model")
    assert model._prepare_messages_for_api(
        [
            {
                "object": "response",
                "output": [
                    {
                        "type": "function_call",
                        "call_id": "submit-1",
                        "name": "submit",
                        "arguments": '{"submission":"done"}',
                    }
                ],
            },
            model.format_message(role="assistant", content="done"),
        ]
    ) == [
        {
            "type": "function_call",
            "call_id": "submit-1",
            "name": "submit",
            "arguments": '{"submission":"done"}',
        },
        {"type": "function_call_output", "call_id": "submit-1", "output": "done"},
        model.format_message(role="assistant", content="done"),
    ]


def test_system_prompt_is_sent_as_top_level_instructions() -> None:
    model = RecordingResponseModel(model_name="test/model")
    model._request(
        [
            model.format_message(role="system", content="Follow repository rules."),
            model.format_message(role="user", content="Inspect the project."),
        ]
    )
    assert model.recorded_request["instructions"] == "Follow repository rules."
    assert [message["role"] for message in model.recorded_request["input"]] == ["user"]


def test_stateful_request_keeps_instructions_while_sending_only_new_items() -> None:
    model = RecordingResponseModel(
        model_name="test/model",
        state_mode="previous_response_id",
        capabilities=ResponsesCapabilities(previous_response_id=True),
    )
    model.previous_response_id = "resp_1"
    model._request(
        [
            model.format_message(role="system", content="Stay read-only."),
            {"object": "response", "id": "resp_1", "output": []},
            {"type": "function_call_output", "call_id": "call_1", "output": "ok"},
        ]
    )
    assert model.recorded_request["instructions"] == "Stay read-only."
    assert model.recorded_request["input"] == [{"type": "function_call_output", "call_id": "call_1", "output": "ok"}]


def test_stateful_mode_requires_capability() -> None:
    with pytest.raises(ValidationError, match="previous_response_id"):
        LitellmResponseModel(model_name="test/model", state_mode="previous_response_id")
    assert (
        LitellmResponseModel(
            model_name="test/model",
            state_mode="previous_response_id",
            capabilities=ResponsesCapabilities(previous_response_id=True),
        ).config.state_mode
        == "previous_response_id"
    )


def test_conversation_mode_requires_capability_and_sends_only_new_items() -> None:
    with pytest.raises(ValidationError, match="conversation"):
        LitellmResponseModel(model_name="test/model", state_mode="conversation", conversation_id="conv_1")
    model = RecordingResponseModel(
        model_name="test/model",
        state_mode="conversation",
        conversation_id="conv_1",
        capabilities=ResponsesCapabilities(conversation=True),
    )
    model._request(
        [
            model.format_message(role="system", content="Keep the rules."),
            {"object": "response", "id": "r1", "output": []},
            model.format_message(role="user", content="next"),
        ]
    )
    assert model.recorded_request["instructions"] == "Keep the rules."
    assert model.recorded_request["input"] == [model.format_message(role="user", content="next")]
    assert model._state_kwargs() == {"store": True, "conversation": "conv_1"}


def test_stateless_capability_requests_encrypted_reasoning() -> None:
    model = LitellmResponseModel(
        model_name="test/model",
        capabilities=ResponsesCapabilities(encrypted_reasoning=True, parallel_tool_calls=True),
    )
    assert model._state_kwargs() == {
        "store": False,
        "include": ["reasoning.encrypted_content"],
        "parallel_tool_calls": True,
    }


def test_incomplete_response_preserves_status_usage_and_reasoning() -> None:
    model = LitellmResponseModel(model_name="test/model", cost_tracking="ignore_errors")
    response = model._finalize_response(
        {
            "id": "r-incomplete",
            "status": "incomplete",
            "incomplete_details": {"reason": "max_output_tokens"},
            "usage": {"input_tokens": 10, "output_tokens": 2},
            "output": [
                {
                    "type": "reasoning",
                    "id": "reasoning-1",
                    "summary": [{"type": "summary_text", "text": "partial plan"}],
                    "encrypted_content": "opaque",
                }
            ],
        },
        [],
    )
    normalized = response["extra"]["model_response"]
    assert normalized["status"] == "incomplete"
    assert normalized["incomplete_details"] == {"reason": "max_output_tokens"}
    assert normalized["usage"] == {"input_tokens": 10, "output_tokens": 2}
    assert normalized["output_items"][0]["encrypted_content"] == "opaque"
    assert response["reasoning_content"] == "partial plan"


def test_native_openai_response_model_is_registered() -> None:
    assert get_model_class("unused", "openai_response").__name__ == "OpenAIResponseModel"


def test_response_formatter_uses_input_image_items() -> None:
    model = LitellmResponseModel(model_name="test/model")
    assert model.format_message(
        role="user",
        content=[{"type": "text", "text": "look"}, {"type": "image_url", "image_url": {"url": "data:x"}}],
    )["content"] == [
        {"type": "input_text", "text": "look"},
        {"type": "input_image", "image_url": "data:x"},
    ]


def test_legacy_bash_response_builds_normalized_model_response() -> None:
    model = LitellmResponseModel(model_name="test/model", cost_tracking="ignore_errors")
    response = model._finalize_response(
        {
            "id": "r1",
            "status": "completed",
            "output": [
                {
                    "type": "function_call",
                    "call_id": "c1",
                    "name": "bash",
                    "arguments": '{"command":"true"}',
                }
            ],
        },
        None,
    )
    assert response["extra"]["model_response"]["tool_calls"] == [
        {"call_id": "c1", "name": "bash", "arguments": {"command": "true"}}
    ]


def test_stream_assembler_matches_completed_response() -> None:
    assembler = ResponsesStreamAssembler()
    for event in [
        {"type": "response.created", "response": {"id": "r1", "status": "in_progress"}},
        {
            "type": "response.output_item.added",
            "output_index": 0,
            "item": {"type": "function_call", "call_id": "a", "name": "read_file", "arguments": ""},
        },
        {"type": "response.function_call_arguments.delta", "output_index": 0, "delta": '{"path":'},
        {"type": "response.function_call_arguments.delta", "output_index": 0, "delta": '"a.py"}'},
        {"type": "response.completed", "response": {"id": "r1", "status": "completed"}},
    ]:
        assembler.add(event)
    response = assembler.finish()
    assert response["status"] == "completed"
    assert json.loads(response["output"][0]["arguments"]) == {"path": "a.py"}


def test_stream_assembler_preserves_incomplete_usage_and_final_reasoning_item() -> None:
    assembler = ResponsesStreamAssembler()
    assembler.add({"type": "response.created", "response": {"id": "r2", "status": "in_progress"}})
    assembler.add(
        {
            "type": "response.output_item.added",
            "output_index": 0,
            "item": {"type": "reasoning", "id": "reasoning-1", "summary": []},
        }
    )
    assembler.add(
        {
            "type": "response.reasoning_summary_text.delta",
            "output_index": 0,
            "summary_index": 0,
            "delta": "working",
        }
    )
    assembler.add(
        {
            "type": "response.output_item.done",
            "output_index": 0,
            "item": {
                "type": "reasoning",
                "id": "reasoning-1",
                "summary": [{"type": "summary_text", "text": "working"}],
                "encrypted_content": "opaque",
            },
        }
    )
    assembler.add(
        {
            "type": "response.incomplete",
            "response": {
                "id": "r2",
                "status": "incomplete",
                "incomplete_details": {"reason": "max_output_tokens"},
                "usage": {"input_tokens": 4, "output_tokens": 2},
            },
        }
    )

    response = assembler.finish()
    assert response["status"] == "incomplete"
    assert response["usage"] == {"input_tokens": 4, "output_tokens": 2}
    assert response["output"][0]["encrypted_content"] == "opaque"
