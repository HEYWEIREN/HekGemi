"""Minimal thread-based orchestration for independent child agents."""

import subprocess
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from uuid import uuid4

from minisweagent.codex_tools import FunctionTool, Tool, object_schema


@dataclass
class AgentTask:
    id: str
    future: Future
    worktree: Path | None = None
    role: Literal["explorer", "worker", "reviewer"] = "worker"


class AgentPool:
    def __init__(self, max_workers: int = 4):
        self.executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="mini-agent")
        self.tasks: dict[str, AgentTask] = {}

    def spawn(self, runner, task: str, role: Literal["explorer", "worker", "reviewer"] = "worker") -> str:
        task_id = uuid4().hex
        self.tasks[task_id] = AgentTask(task_id, self.executor.submit(runner, task), role=role)
        return task_id

    def wait(self, task_id: str):
        return self.tasks[task_id].future.result()

    def interrupt(self, task_id: str) -> bool:
        return self.tasks[task_id].future.cancel()

    def summary(self, task_id: str) -> dict:
        task = self.tasks[task_id]
        result = None
        error = ""
        if task.future.done() and not task.future.cancelled():
            try:
                result = task.future.result()
            except Exception as exception:
                error = str(exception) or type(exception).__name__
        return {
            "id": task.id,
            "role": task.role,
            "worktree": str(task.worktree) if task.worktree else "",
            "done": task.future.done(),
            "cancelled": task.future.cancelled(),
            "result": result,
            "error": error,
        }

    def spawn_in_worktree(self, repository: Path, worktrees_root: Path, runner, task: str) -> str:
        task_id = uuid4().hex
        worktrees_root = worktrees_root.resolve()
        worktree = (worktrees_root / task_id).resolve()
        if not worktree.is_relative_to(worktrees_root):
            raise ValueError("Child worktree is outside the configured root")
        worktrees_root.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["git", "-C", str(repository), "worktree", "add", "-b", f"codex/agent-{task_id[:8]}", str(worktree)],
            check=True,
            capture_output=True,
            text=True,
        )
        self.tasks[task_id] = AgentTask(task_id, self.executor.submit(runner, task, worktree), worktree, "worker")
        return task_id


def multiagent_tools(pool: AgentPool, runner) -> list[Tool]:
    string = {"type": "string"}
    return [
        FunctionTool(
            "spawn_agent",
            "Start an explorer, worker, or reviewer child agent.",
            object_schema(
                {
                    "task": string,
                    "role": {"type": "string", "enum": ["explorer", "worker", "reviewer"]},
                },
                ["task", "role"],
            ),
            "execute",
            lambda arguments, context: pool.spawn(runner, arguments["task"], arguments["role"]),
        ),
        FunctionTool(
            "wait_agent",
            "Wait for a child agent and return its result.",
            object_schema({"task_id": string}, ["task_id"]),
            "read",
            lambda arguments, context: {"output": pool.wait(arguments["task_id"])},
        ),
        FunctionTool(
            "interrupt_agent",
            "Cancel a child agent that has not started running.",
            object_schema({"task_id": string}, ["task_id"]),
            "execute",
            lambda arguments, context: {"output": str(pool.interrupt(arguments["task_id"]))},
        ),
    ]


def thread_agent_tools(manager, parent_thread_id: str) -> list[Tool]:
    string = {"type": "string"}
    return [
        FunctionTool(
            "spawn_agent",
            "Start an independent explorer, worker, or reviewer child thread.",
            object_schema(
                {
                    "task": string,
                    "role": {"type": "string", "enum": ["explorer", "worker", "reviewer"]},
                },
                ["task", "role"],
            ),
            "execute",
            lambda arguments, context: manager.spawn_agent(
                parent_thread_id, arguments["task"], role=arguments["role"]
            ).to_dict(),
        ),
        FunctionTool(
            "wait_agent",
            "Wait for a child thread and return only its summary and worktree reference.",
            object_schema({"thread_id": string}, ["thread_id"]),
            "read",
            lambda arguments, context: manager.wait_agent(arguments["thread_id"]),
        ),
        FunctionTool(
            "steer_agent",
            "Send additional instructions to a running child thread.",
            object_schema({"thread_id": string, "message": string}, ["thread_id", "message"]),
            "execute",
            lambda arguments, context: {
                "turnId": manager.steer_turn(arguments["thread_id"], arguments["message"])
            },
        ),
        FunctionTool(
            "interrupt_agent",
            "Interrupt a running child thread.",
            object_schema({"thread_id": string}, ["thread_id"]),
            "execute",
            lambda arguments, context: manager.interrupt_agent(arguments["thread_id"]).to_dict(),
        ),
    ]
