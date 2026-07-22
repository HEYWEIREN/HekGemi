import json
import logging
import time
from collections.abc import Callable
from typing import Literal

import litellm
from pydantic import model_validator

from minisweagent.codex_types import ModelResponse, ResponsesCapabilities, ToolCall
from minisweagent.exceptions import FormatError
from minisweagent.models import GLOBAL_MODEL_STATS
from minisweagent.models.litellm_model import LitellmModel, LitellmModelConfig
from minisweagent.models.utils.actions_toolcall_response import (
    BASH_TOOL_RESPONSE_API,
    finish_reason_from_responses_api,
    format_toolcall_observation_messages,
    parse_toolcall_actions_response,
)
from minisweagent.models.utils.retry import retry
from minisweagent.responses_stream import ResponsesStreamAssembler

logger = logging.getLogger("litellm_response_model")


class LitellmResponseModelConfig(LitellmModelConfig):
    state_mode: Literal["stateless", "previous_response_id", "conversation"] = "stateless"
    conversation_id: str = ""
    capabilities: ResponsesCapabilities = ResponsesCapabilities()
    built_in_tools: list[str] = []

    @model_validator(mode="after")
    def validate_capabilities(self):
        if self.state_mode == "previous_response_id" and not self.capabilities.previous_response_id:
            raise ValueError("previous_response_id state requires capabilities.previous_response_id=true")
        if self.state_mode == "conversation" and not self.capabilities.conversation:
            raise ValueError("conversation state requires capabilities.conversation=true")
        unsupported = set(self.built_in_tools) - set(self.capabilities.built_in_tools)
        if unsupported:
            raise ValueError(f"Built-in tools are not declared by the endpoint: {', '.join(sorted(unsupported))}")
        return self


class LitellmResponseModel(LitellmModel):
    def __init__(self, *, config_class: Callable = LitellmResponseModelConfig, **kwargs):
        super().__init__(config_class=config_class, **kwargs)
        self.previous_response_id = ""
        self._state_fallback = False

    def format_message(self, **kwargs) -> dict:
        content = kwargs.get("content", "")
        if isinstance(content, str):
            content = [{"type": "input_text", "text": content}]
        else:
            content = [self._format_input_item(item) for item in content]
        message = {"type": "message", "role": kwargs.get("role", "user"), "content": content}
        if extra := kwargs.get("extra"):
            message["extra"] = extra
        return message

    @staticmethod
    def _format_input_item(item: dict) -> dict:
        if item.get("type") == "text":
            return {"type": "input_text", "text": item["text"]}
        if item.get("type") == "image_url":
            image_url = item["image_url"]
            result = {"type": "input_image", "image_url": image_url.get("url", image_url)}
            if isinstance(image_url, dict) and (detail := image_url.get("detail")):
                result["detail"] = detail
            return result
        return item

    def _prepare_messages_for_api(self, messages: list[dict]) -> list[dict]:
        """Flatten response objects while preserving every output item."""
        if self.config.state_mode != "stateless" and not self._state_fallback and (
            self.previous_response_id or self.config.state_mode == "conversation"
        ):
            last_response = max(
                (index for index, message in enumerate(messages) if message.get("object") == "response"),
                default=-1,
            )
            messages = messages[last_response + 1 :]
        output_call_ids = {
            message.get("call_id") for message in messages if message.get("type") == "function_call_output"
        }
        result = []
        for msg in messages:
            if msg.get("object") == "response":
                for item in msg.get("output", []):
                    result.append(self._response_item_for_input(item))
                for item in msg.get("output", []):
                    if (
                        item.get("type") == "function_call"
                        and item.get("name") == "submit"
                        and item.get("call_id") not in output_call_ids
                    ):
                        arguments = json.loads(item.get("arguments", "{}"))
                        result.append(
                            {
                                "type": "function_call_output",
                                "call_id": item["call_id"],
                                "output": str(arguments.get("submission", "Submitted")),
                            }
                        )
            elif msg.get("role") != "system":
                result.append({k: v for k, v in msg.items() if k != "extra"})
        return result

    @staticmethod
    def _response_item_for_input(item: dict) -> dict:
        excluded = {"extra"}
        if item.get("type") in {"message", "reasoning", "function_call"}:
            excluded.add("status")
        return {k: v for k, v in item.items() if k not in excluded and v is not None}

    @staticmethod
    def _system_instructions(messages: list[dict]) -> str:
        instructions = []
        for message in messages:
            if message.get("role") != "system":
                continue
            content = message.get("content", "")
            if isinstance(content, str):
                instructions.append(content)
            else:
                instructions.extend(
                    item.get("text", "")
                    for item in content
                    if isinstance(item, dict) and item.get("type") in {"text", "input_text"}
                )
        return "\n\n".join(filter(None, instructions))

    def _request_kwargs(self, messages: list[dict], kwargs: dict) -> dict:
        if not (instructions := self._system_instructions(messages)):
            return kwargs
        configured = kwargs.get("instructions", self.config.model_kwargs.get("instructions", ""))
        return kwargs | {"instructions": "\n\n".join(filter(None, [configured, instructions]))}

    def _query(self, messages: list[dict[str, str]], *, tools: list[dict] | None = None, **kwargs):
        force_stateless = kwargs.pop("_force_stateless", False)
        state_kwargs = self._state_kwargs(force_stateless)
        try:
            return litellm.responses(
                model=self.config.model_name,
                input=messages,
                tools=self._api_tools(tools),
                **(self.config.model_kwargs | state_kwargs | kwargs),
            )
        except litellm.exceptions.AuthenticationError as e:
            e.message += " You can permanently set your API key with `mini-extra config set KEY VALUE`."
            raise e

    def _state_kwargs(self, force_stateless: bool = False) -> dict:
        state_kwargs = {"store": False}
        if self.config.state_mode == "previous_response_id" and not force_stateless and not self._state_fallback:
            state_kwargs = {"store": True}
            if self.previous_response_id:
                state_kwargs["previous_response_id"] = self.previous_response_id
        elif self.config.state_mode == "conversation" and not force_stateless and not self._state_fallback:
            if not self.config.conversation_id:
                raise ValueError("conversation state requires conversation_id for this provider")
            state_kwargs = {"store": True, "conversation": self.config.conversation_id}
        if self.config.capabilities.encrypted_reasoning and (force_stateless or self.config.state_mode == "stateless"):
            include = list(self.config.model_kwargs.get("include", []))
            if "reasoning.encrypted_content" not in include:
                include.append("reasoning.encrypted_content")
            state_kwargs["include"] = include
        if self.config.capabilities.parallel_tool_calls:
            state_kwargs["parallel_tool_calls"] = True
        return state_kwargs

    def _api_tools(self, tools: list[dict] | None) -> list[dict]:
        local_tools = [BASH_TOOL_RESPONSE_API] if tools is None else tools
        return [*local_tools, *({"type": name} for name in self.config.built_in_tools)]

    def query(
        self,
        messages: list[dict[str, str]],
        *,
        tools: list[dict] | None = None,
        require_tool_call: bool = True,
        **kwargs,
    ) -> dict:
        try:
            response = self._request(messages, tools=tools, **kwargs)
        except Exception as error:
            state_errors = tuple(
                error_type
                for name in ("BadRequestError", "NotFoundError")
                if (error_type := getattr(litellm, name, None)) is not None
            )
            using_server_state = self.config.state_mode != "stateless" and not self._state_fallback
            if not (using_server_state and state_errors and isinstance(error, state_errors)):
                raise
            self.previous_response_id = ""
            self._state_fallback = True
            response = self._request(messages, tools=tools, _force_stateless=True, **kwargs)
        return self._finalize_response(response, tools, require_tool_call=require_tool_call)

    def _request(self, messages: list[dict], *, tools: list[dict] | None = None, **kwargs):
        kwargs = self._request_kwargs(messages, kwargs)
        for attempt in retry(logger=logger, abort_exceptions=self.abort_exceptions):
            with attempt:
                response = self._query(self._prepare_messages_for_api(messages), tools=tools, **kwargs)
        return response

    def query_stream(
        self,
        messages: list[dict[str, str]],
        *,
        tools: list[dict] | None = None,
        event_sink: Callable[[object], None] | None = None,
        require_tool_call: bool = True,
        **kwargs,
    ) -> dict:
        if not self.config.capabilities.streaming:
            raise ValueError("Streaming is not declared by this endpoint")
        assembler = ResponsesStreamAssembler()
        kwargs = self._request_kwargs(messages, kwargs)
        for event in self._query(self._prepare_messages_for_api(messages), tools=tools, stream=True, **kwargs):
            assembler.add(event)
            if event_sink:
                event_sink(event)
        return self._finalize_response(assembler.finish(), tools, require_tool_call=require_tool_call)

    def _finalize_response(
        self, response, tools: list[dict] | None, *, require_tool_call: bool = True
    ) -> dict:
        cost_output = self._calculate_cost(response)
        GLOBAL_MODEL_STATS.add(cost_output["cost"])
        try:
            status = response.get("status", "") if isinstance(response, dict) else getattr(response, "status", "")
            actions = (
                []
                if status == "incomplete"
                else self._parse_actions(response, tools, require_tool_call=require_tool_call)
            )
        except FormatError as e:
            # hasattr guard: litellm.responses() returns a pydantic object, but tests
            # may inject a plain dict; dict(response) is the correct fallback in that case.
            # Inner try: if serialization itself fails, repr() guarantees the key is always set.
            try:
                e.messages[0]["extra"]["response"] = (
                    response.model_dump(mode="json") if hasattr(response, "model_dump") else dict(response)
                )
            except Exception:
                e.messages[0]["extra"]["response"] = repr(response)
            serialized = e.messages[0]["extra"]["response"]
            e.messages[0]["extra"]["usage"] = (serialized.get("usage") or {}) if isinstance(serialized, dict) else {}
            e.messages[0]["extra"]["cost"] = cost_output["cost"]
            raise
        serialized = response.model_dump(mode="json") if hasattr(response, "model_dump") else dict(response)
        message = serialized
        message["role"] = "assistant"
        reasoning = [
            summary.get("text", "")
            for item in message.get("output", [])
            if item.get("type") == "reasoning"
            for summary in item.get("summary", [])
        ]
        if any(reasoning):
            message["reasoning_content"] = "\n".join(filter(None, reasoning))
        self.previous_response_id = message.get("id", "")
        model_response = ModelResponse(
            output_items=message.get("output", []),
            tool_calls=[
                ToolCall(
                    action["tool_call_id"],
                    action.get("tool_name", "bash"),
                    action["arguments"] if "arguments" in action else {"command": action["command"]},
                )
                for action in actions
            ],
            response_id=message.get("id", ""),
            status=message.get("status", ""),
            usage=message.get("usage") or {},
            incomplete_details=message.get("incomplete_details") or {},
            raw_response=message,
        )
        message["extra"] = {
            "actions": actions,
            "model_response": model_response.to_dict(),
            **cost_output,
            "timestamp": time.time(),
        }
        return message

    def _parse_actions(
        self, response, tools: list[dict] | None = None, *, require_tool_call: bool = True
    ) -> list[dict]:
        return parse_toolcall_actions_response(
            response.get("output", []) if isinstance(response, dict) else getattr(response, "output", []),
            format_error_template=self.config.format_error_template,
            template_kwargs={"finish_reason": finish_reason_from_responses_api(response)},
            allowed_tools={tool["name"] for tool in tools} if tools else None,
            require_tool_call=require_tool_call,
        )

    def format_observation_messages(
        self, message: dict, outputs: list[dict], template_vars: dict | None = None
    ) -> list[dict]:
        """Format execution outputs into tool result messages."""
        actions = message.get("extra", {}).get("actions", [])
        return format_toolcall_observation_messages(
            actions=actions,
            outputs=outputs,
            observation_template=self.config.observation_template,
            template_vars=template_vars,
            multimodal_regex=self.config.multimodal_regex,
        )
