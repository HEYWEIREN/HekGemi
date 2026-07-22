"""Host-side hooks, skills, plugins, MCP and browser adapters."""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from minisweagent.codex_tools import FunctionTool, Tool
from minisweagent.codex_types import ToolCall, ToolResult, ToolRisk


@dataclass
class HookManager:
    pre_tool_use: list[Callable[[ToolCall, Tool], None]] = field(default_factory=list)
    post_tool_use: list[Callable[[ToolCall, ToolResult], None]] = field(default_factory=list)
    turn_start: list[Callable[[str], None]] = field(default_factory=list)
    turn_complete: list[Callable[[Any], None]] = field(default_factory=list)
    approval_requested: list[Callable[[ToolCall, Tool], None]] = field(default_factory=list)

    def before(self, call: ToolCall, tool: Tool) -> None:
        for hook in self.pre_tool_use:
            hook(call, tool)

    def after(self, call: ToolCall, result: ToolResult) -> None:
        for hook in self.post_tool_use:
            hook(call, result)

    def on_turn_start(self, user_input: str) -> None:
        for hook in self.turn_start:
            hook(user_input)

    def on_turn_complete(self, result: Any) -> None:
        for hook in self.turn_complete:
            hook(result)

    def on_approval_requested(self, call: ToolCall, tool: Tool) -> None:
        for hook in self.approval_requested:
            hook(call, tool)


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    path: Path

    @property
    def instructions(self) -> str:
        return self.path.read_text(encoding="utf-8")

    def metadata(self) -> dict[str, str]:
        return {"name": self.name, "description": self.description, "path": str(self.path)}


@dataclass(frozen=True)
class PluginBundle:
    root: Path
    manifest: dict[str, Any]
    skills: tuple[Skill, ...]


def load_skills(*roots: Path) -> list[Skill]:
    skills = []
    for root in roots:
        if not root.is_dir():
            continue
        for path in root.rglob("SKILL.md"):
            text = path.read_text(encoding="utf-8")
            name = next(
                (
                    line.removeprefix("name:").strip().strip('"')
                    for line in text.splitlines()
                    if line.startswith("name:")
                ),
                path.parent.name,
            )
            description = next(
                (
                    line.removeprefix("description:").strip().strip('"')
                    for line in text.splitlines()
                    if line.startswith("description:")
                ),
                "",
            )
            skills.append(Skill(name, description, path))
    return skills


class MCPClient(Protocol):
    def call_tool(self, name: str, arguments: dict[str, Any]) -> str | dict[str, Any]: ...


def mcp_tool(client: MCPClient, definition: dict[str, Any], risk: ToolRisk = "network") -> Tool:
    return FunctionTool(
        definition["name"],
        definition.get("description", "MCP tool"),
        definition.get("inputSchema", {"type": "object", "properties": {}}),
        risk,
        lambda arguments, context: client.call_tool(definition["name"], arguments),
    )


def browser_tool(handler: Callable[[dict[str, Any]], str | dict[str, Any]]) -> Tool:
    return FunctionTool(
        "browser",
        "Open, inspect, or capture a web page through the configured browser host.",
        {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["open", "click", "type", "screenshot", "content", "console", "network"],
                },
                "url": {"type": "string"},
                "selector": {"type": "string"},
                "text": {"type": "string"},
                "path": {"type": "string"},
                "confirmed": {"type": "boolean"},
            },
            "required": ["action"],
            "additionalProperties": True,
        },
        "network",
        lambda arguments, context: handler(arguments),
    )


def load_plugin_manifest(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def load_plugin(root: Path) -> PluginBundle:
    manifest_path = root / ".codex-plugin" / "plugin.json"
    if not manifest_path.is_file():
        raise ValueError(f"Plugin manifest not found: {manifest_path}")
    return PluginBundle(root, load_plugin_manifest(manifest_path), tuple(load_skills(root / "skills")))


def load_hook_manager(environment, *roots: Path) -> HookManager:
    manager = HookManager()
    event_fields = {
        "PreToolUse": "pre_tool_use",
        "PostToolUse": "post_tool_use",
        "TurnStart": "turn_start",
        "TurnComplete": "turn_complete",
        "ApprovalRequested": "approval_requested",
    }
    for root in roots:
        if not root.is_dir():
            continue
        for path in sorted(root.glob("*.json")):
            config = json.loads(path.read_text(encoding="utf-8"))
            field_name = event_fields.get(config.get("event"))
            if field_name is None or not config.get("command"):
                raise ValueError(f"Invalid hook configuration: {path}")

            def run(*args, command=str(config["command"]), blocking=bool(config.get("blocking"))) -> None:
                result = environment.execute({"command": command})
                if blocking and result.get("returncode"):
                    raise RuntimeError(result.get("output") or f"Hook failed: {command}")

            getattr(manager, field_name).append(run)
    return manager
