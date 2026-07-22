"""Shared data contracts for the Responses-first agent."""

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

ToolRisk = Literal["read", "write", "execute", "network"]


@dataclass(frozen=True)
class ResponsesCapabilities:
    streaming: bool = False
    parallel_tool_calls: bool = False
    previous_response_id: bool = False
    conversation: bool = False
    encrypted_reasoning: bool = False
    built_in_tools: tuple[str, ...] = ()


@dataclass(frozen=True)
class ToolCall:
    call_id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class ToolResult:
    call_id: str
    output: str
    is_error: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ModelResponse:
    output_items: list[dict[str, Any]]
    tool_calls: list[ToolCall]
    response_id: str = ""
    status: str = ""
    usage: dict[str, Any] = field(default_factory=dict)
    incomplete_details: dict[str, Any] = field(default_factory=dict)
    raw_response: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
