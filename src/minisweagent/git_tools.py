"""Git tools and review result contracts."""

import shlex
from dataclasses import dataclass
from typing import Literal

from minisweagent.codex_tools import FunctionTool, Tool, ToolContext, object_schema


@dataclass(frozen=True)
class ReviewFinding:
    title: str
    body: str
    file: str
    start: int
    end: int | None = None
    priority: Literal[0, 1, 2, 3] = 2


def _git(context: ToolContext, *args: str) -> dict:
    return context.environment.execute({"command": shlex.join(["git", *args])})


def _diff(arguments: dict, context: ToolContext) -> dict:
    target = arguments.get("target", "working-tree")
    revision = arguments.get("revision", "")
    if target == "working-tree":
        args = ("diff", "HEAD")
    elif target == "commit":
        args = ("show", "--format=fuller", revision)
    else:
        args = ("diff", revision or "HEAD")
    return _git(context, *args, "--no-ext-diff", "--no-color")


def git_tools() -> list[Tool]:
    string = {"type": "string"}
    return [
        FunctionTool(
            "git_status",
            "Show repository status.",
            object_schema({}, []),
            "read",
            lambda arguments, context: _git(context, "status", "--short"),
        ),
        FunctionTool(
            "git_diff",
            "Show uncommitted changes, one commit, or changes relative to a base.",
            object_schema(
                {
                    "target": {"type": "string", "enum": ["working-tree", "commit", "base"]},
                    "revision": string,
                },
                [],
            ),
            "read",
            _diff,
        ),
        FunctionTool(
            "git_worktree",
            "Create a Git worktree for an existing or new branch.",
            object_schema({"path": string, "branch": string}, ["path", "branch"]),
            "write",
            lambda arguments, context: _git(context, "worktree", "add", "-b", arguments["branch"], arguments["path"]),
        ),
    ]
