"""Native OpenAI SDK transport for the canonical Responses model contract."""

from collections.abc import Callable
from typing import Any

from openai import OpenAI

from minisweagent.codex_types import ResponsesCapabilities
from minisweagent.models.litellm_response_model import LitellmResponseModel, LitellmResponseModelConfig

# LiteLLM-only knobs that must not be forwarded to openai.responses.create.
_LITELLM_ONLY_KWARGS = frozenset({"drop_params", "timeout", "num_retries", "caching", "cache"})


class OpenAIResponseModelConfig(LitellmResponseModelConfig):
    client_kwargs: dict[str, Any] = {}
    capabilities: ResponsesCapabilities = ResponsesCapabilities(
        streaming=True,
        parallel_tool_calls=True,
        previous_response_id=True,
        conversation=True,
        encrypted_reasoning=True,
    )


class OpenAIResponseModel(LitellmResponseModel):
    def __init__(self, *, config_class: Callable = OpenAIResponseModelConfig, **kwargs):
        super().__init__(config_class=config_class, **kwargs)
        self.client = OpenAI(**self.config.client_kwargs)
        if self.config.state_mode == "conversation" and not self.config.conversation_id:
            self.config.conversation_id = self.client.conversations.create().id

    def _query(self, messages: list[dict], *, tools: list[dict] | None = None, **kwargs):
        force_stateless = kwargs.pop("_force_stateless", False)
        params = {
            key: value
            for key, value in (self.config.model_kwargs | self._state_kwargs(force_stateless) | kwargs).items()
            if key not in _LITELLM_ONLY_KWARGS
        }
        return self.client.responses.create(
            model=self.config.model_name,
            input=messages,
            tools=self._api_tools(tools),
            **params,
        )

    def _calculate_cost(self, response) -> dict[str, float]:
        return {"cost": 0.0}
