"""Provider-neutral assembly of Responses streaming events."""

from dataclasses import dataclass, field
from typing import Any


def _value(event: Any, name: str, default=None):
    return event.get(name, default) if isinstance(event, dict) else getattr(event, name, default)


@dataclass
class ResponsesStreamAssembler:
    response: dict[str, Any] = field(default_factory=dict)
    output_items: dict[int, dict[str, Any]] = field(default_factory=dict)

    def _item(self, index: int, default: dict[str, Any]) -> dict[str, Any]:
        return self.output_items.setdefault(index, default)

    def _content(self, index: int, content_index: int, default: dict[str, Any]) -> dict[str, Any]:
        item = self._item(index, {"type": "message", "role": "assistant", "content": []})
        content = item.setdefault("content", [])
        while len(content) <= content_index:
            content.append({})
        if not content[content_index]:
            content[content_index] = default
        return content[content_index]

    def add(self, event: Any) -> None:
        event_type = _value(event, "type", "")
        if event_type in {"response.created", "response.completed", "response.incomplete"}:
            response = _value(event, "response", {})
            self.response |= response if isinstance(response, dict) else response.model_dump()
            return
        index = int(_value(event, "output_index", 0))
        if event_type in {"response.output_item.added", "response.output_item.done"}:
            item = _value(event, "item", {})
            self.output_items[index] = item if isinstance(item, dict) else item.model_dump()
        elif event_type == "response.function_call_arguments.delta":
            self.output_items.setdefault(index, {"type": "function_call", "arguments": ""})["arguments"] += _value(
                event, "delta", ""
            )
        elif event_type == "response.output_text.delta":
            content = self._content(
                index,
                int(_value(event, "content_index", 0)),
                {"type": "output_text", "text": ""},
            )
            content["text"] = content.get("text", "") + _value(event, "delta", "")
        elif event_type == "response.refusal.delta":
            content = self._content(
                index,
                int(_value(event, "content_index", 0)),
                {"type": "refusal", "refusal": ""},
            )
            content["refusal"] = content.get("refusal", "") + _value(event, "delta", "")
        elif event_type == "response.reasoning_summary_part.added":
            item = self._item(index, {"type": "reasoning", "summary": []})
            part = _value(event, "part", {})
            item.setdefault("summary", []).append(part if isinstance(part, dict) else part.model_dump())
        elif event_type == "response.reasoning_summary_text.delta":
            item = self._item(index, {"type": "reasoning", "summary": []})
            summary_index = int(_value(event, "summary_index", 0))
            summary = item.setdefault("summary", [])
            while len(summary) <= summary_index:
                summary.append({"type": "summary_text", "text": ""})
            summary[summary_index]["text"] = summary[summary_index].get("text", "") + _value(
                event, "delta", ""
            )

    def finish(self) -> dict[str, Any]:
        response = dict(self.response)
        response["output"] = [self.output_items[index] for index in sorted(self.output_items)] or response.get(
            "output", []
        )
        return response
