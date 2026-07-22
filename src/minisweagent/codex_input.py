"""Codex-compatible structured user input."""

import base64
import mimetypes
from pathlib import Path
from typing import Any

UserInput = list[dict[str, Any]]
UserInputValue = str | UserInput

_FIELDS = {
    "text": ({"text"}, {"text_elements"}),
    "image": ({"url"}, {"detail"}),
    "localImage": ({"path"}, {"detail"}),
    "audio": ({"url"}, set()),
    "localAudio": ({"path"}, set()),
    "skill": ({"name", "path"}, set()),
    "mention": ({"name", "path"}, set()),
}
_IMAGE_DETAILS = {"auto", "low", "high", "original"}


def normalize_user_input(value: UserInputValue) -> UserInput:
    items = [{"type": "text", "text": value, "text_elements": []}] if isinstance(value, str) else value
    if not isinstance(items, list) or not items:
        raise ValueError("Turn input must be a non-empty UserInput array")
    normalized = []
    for index, item in enumerate(items):
        if not isinstance(item, dict) or item.get("type") not in _FIELDS:
            raise ValueError(f"Invalid UserInput at index {index}")
        item_type = item["type"]
        required, optional = _FIELDS[item_type]
        missing = required - item.keys()
        unknown = item.keys() - required - optional - {"type"}
        if missing:
            raise ValueError(f"UserInput {item_type} missing fields: {', '.join(sorted(missing))}")
        if unknown:
            raise ValueError(f"UserInput {item_type} has unknown fields: {', '.join(sorted(unknown))}")
        for field in required:
            if not isinstance(item[field], str) or not item[field]:
                raise ValueError(f"UserInput {item_type}.{field} must be a non-empty string")
        if detail := item.get("detail"):
            if detail not in _IMAGE_DETAILS:
                raise ValueError(f"UserInput {item_type}.detail must be an ImageDetail")
        current = dict(item)
        if item_type == "text":
            current["text_elements"] = _normalize_text_elements(item["text"], item.get("text_elements", []))
        normalized.append(current)
    if not any(item["type"] != "text" or item["text"].strip() for item in normalized):
        raise ValueError("Turn input must not be empty")
    return normalized


def _normalize_text_elements(text: str, elements: Any) -> list[dict[str, Any]]:
    if not isinstance(elements, list):
        raise ValueError("UserInput text.text_elements must be an array")
    size = len(text.encode())
    for element in elements:
        if not isinstance(element, dict) or set(element) != {"byteRange", "placeholder"}:
            raise ValueError("UserInput text element must contain byteRange and placeholder")
        byte_range = element["byteRange"]
        if (
            not isinstance(byte_range, dict)
            or set(byte_range) != {"start", "end"}
            or not all(isinstance(byte_range[key], int) and not isinstance(byte_range[key], bool) for key in byte_range)
            or not 0 <= byte_range["start"] <= byte_range["end"] <= size
            or not isinstance(element["placeholder"], (str, type(None)))
        ):
            raise ValueError("UserInput text element has an invalid byte range or placeholder")
    return [dict(element) for element in elements]


def user_input_text(value: UserInputValue) -> str:
    labels = []
    for item in normalize_user_input(value):
        item_type = item["type"]
        if item_type == "text":
            labels.append(item["text"])
        elif item_type in {"image", "audio"}:
            labels.append(f"[{item_type.title()}]")
        elif item_type in {"localImage", "localAudio"}:
            labels.append(f"[{item_type.removeprefix('local')}: {item['path']}]")
        elif item_type == "skill":
            labels.append(f"${item['name']}")
        else:
            labels.append(f"@{item['name']}")
    return "\n".join(labels)


def user_input_model_content(value: UserInputValue, *, text_override: str | None = None) -> list[dict[str, Any]]:
    content = [] if text_override is None else [{"type": "text", "text": text_override}]
    for item in normalize_user_input(value):
        item_type = item["type"]
        if item_type == "text":
            if text_override is None:
                content.append({"type": "text", "text": item["text"]})
        elif item_type in {"image", "localImage"}:
            url = item["url"] if item_type == "image" else _data_url(Path(item["path"]))
            image_url = {"url": url}
            if detail := item.get("detail"):
                image_url["detail"] = detail
            content.append({"type": "image_url", "image_url": image_url})
        elif item_type in {"audio", "localAudio"}:
            url = item["url"] if item_type == "audio" else _data_url(Path(item["path"]))
            content.append({"type": "input_audio", "audio_url": url})
        elif item_type == "mention":
            content.append({"type": "text", "text": f"Mentioned {item['name']}: {item['path']}"})
    return content


def _data_url(path: Path) -> str:
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode()}"
