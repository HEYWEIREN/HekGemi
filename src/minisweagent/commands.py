"""Shared slash-command metadata for HekGemi clients."""

from dataclasses import asdict, dataclass
from typing import Literal

CommandHandler = Literal["client", "rpc", "agent", "unavailable"]
CommandMaturity = Literal["stable", "beta", "experimental", "unavailable"]


@dataclass(frozen=True)
class CommandSpec:
    name: str
    description: str
    handler: CommandHandler
    maturity: CommandMaturity = "stable"
    aliases: tuple[str, ...] = ()
    argument: str = ""
    states: tuple[str, ...] = ("idle", "running")
    confirmation: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


COMMAND_SPECS = (
    CommandSpec("/help", "Show available commands.", "client"),
    CommandSpec("/status", "Show thread, model, sandbox, Git and usage status.", "client"),
    CommandSpec("/raw", "Toggle diagnostic protocol events.", "client"),
    CommandSpec("/copy", "Copy the latest assistant or plan message.", "client", maturity="beta"),
    CommandSpec("/model", "Select the model for subsequent turns.", "rpc", argument="MODEL", states=("idle",)),
    CommandSpec(
        "/permissions",
        "Set read-only, workspace-write or danger-full-access.",
        "rpc",
        argument="PROFILE",
        states=("idle",),
        confirmation=True,
    ),
    CommandSpec("/threads", "Browse and switch historical threads.", "client", argument="[SEARCH]"),
    CommandSpec("/resume", "Resume a thread or open the thread picker.", "rpc", argument="[THREAD_ID]"),
    CommandSpec("/fork", "Fork the current thread.", "rpc", states=("idle",)),
    CommandSpec("/new", "Create a new thread.", "rpc"),
    CommandSpec("/rename", "Rename the current thread.", "rpc", argument="NAME", states=("idle",)),
    CommandSpec("/archive", "Archive the current thread.", "rpc", states=("idle",)),
    CommandSpec("/goal", "Set the current thread goal metadata.", "rpc", argument="GOAL", maturity="beta"),
    CommandSpec("/diff", "Open the working-tree diff.", "rpc"),
    CommandSpec("/review", "Start an independent working-tree review.", "rpc", maturity="beta"),
    CommandSpec("/agent", "List child agents.", "rpc", maturity="beta"),
    CommandSpec("/ps", "List background terminal sessions.", "rpc", maturity="beta"),
    CommandSpec("/stop", "Stop a background terminal session.", "rpc", maturity="beta", argument="SESSION_ID"),
    CommandSpec("/interrupt", "Interrupt the active turn.", "rpc", aliases=("/stop-turn",), states=("running",)),
    CommandSpec("/approve", "Approve the pending action.", "rpc", argument="once|turn|thread"),
    CommandSpec("/reject", "Reject the pending action.", "rpc", argument="REASON"),
    CommandSpec("/skills", "List available skills.", "rpc", maturity="beta"),
    CommandSpec("/plugins", "List installed plugins.", "rpc", maturity="beta"),
    CommandSpec("/mcp", "List MCP server status.", "rpc", maturity="beta"),
    CommandSpec(
        "/plan", "Switch subsequent turns to experimental plan policy.", "agent", maturity="experimental", states=("idle",)
    ),
    CommandSpec(
        "/work", "Leave the experimental plan policy.", "agent", maturity="experimental", states=("idle",)
    ),
    CommandSpec("/compact", "Compact conversation context with the active model.", "agent"),
    CommandSpec("/personality", "Personality instructions are not implemented.", "unavailable", maturity="unavailable"),
    CommandSpec("/feedback", "Feedback submission is not implemented.", "unavailable", maturity="unavailable"),
    CommandSpec("/mention", "IDE mention injection is not implemented.", "unavailable", maturity="unavailable"),
    CommandSpec("/exit", "Exit the TUI.", "client", aliases=("/quit",)),
)

COMMANDS = {name: spec for spec in COMMAND_SPECS for name in (spec.name, *spec.aliases)}


def resolve_command(name: str) -> CommandSpec:
    try:
        return COMMANDS[name]
    except KeyError as error:
        raise ValueError(f"Unknown command: {name}") from error


def command_specs() -> list[dict]:
    return [spec.to_dict() for spec in COMMAND_SPECS]
