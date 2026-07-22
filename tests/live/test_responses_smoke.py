import os

import pytest

from minisweagent.models.litellm_response_model import LitellmResponseModel


@pytest.mark.live
@pytest.mark.parametrize(
    ("model_env", "base_url_env"), [("HEKGEMI_OPENAI_MODEL", ""), ("HEKGEMI_COMPAT_MODEL", "HEKGEMI_COMPAT_BASE_URL")]
)
def test_responses_endpoint_smoke(model_env: str, base_url_env: str) -> None:
    model_name = os.getenv(model_env)
    if not model_name:
        pytest.skip(f"{model_env} is not configured")
    model_kwargs = {"api_base": os.environ[base_url_env]} if base_url_env else {}
    if base_url_env and (api_key := os.getenv("HEKGEMI_COMPAT_API_KEY")):
        model_kwargs["api_key"] = api_key
    model = LitellmResponseModel(model_name=model_name, model_kwargs=model_kwargs, cost_tracking="ignore_errors")
    response = model.query(
        [{"role": "user", "content": "Call the echo tool once."}],
        tools=[
            {
                "type": "function",
                "name": "echo",
                "description": "Echo text",
                "parameters": {
                    "type": "object",
                    "properties": {"text": {"type": "string"}},
                    "required": ["text"],
                    "additionalProperties": False,
                },
            }
        ],
    )
    assert response["extra"]["actions"][0]["tool_name"] == "echo"
