from minisweagent.models.litellm_response_model import LitellmResponseModel


def test_format_input_image_preserves_detail() -> None:
    assert LitellmResponseModel._format_input_item(
        {"type": "image_url", "image_url": {"url": "data:image/png;base64,cG5n", "detail": "high"}}
    ) == {"type": "input_image", "image_url": "data:image/png;base64,cG5n", "detail": "high"}
