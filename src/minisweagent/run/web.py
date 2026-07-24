"""Local web workbench for HekGemi — same configured_manager stack as TUI."""

import asyncio
import difflib
import json
import os
import subprocess
import time
from pathlib import Path
from typing import Literal

import typer
import uvicorn
from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from minisweagent.app_server import AppServer
from minisweagent.config import builtin_config_dir, get_config_from_spec
from minisweagent.run.hekgemi import configured_manager, default_home
from minisweagent.runtime import ThreadStatus, ThreadViewState

DEFAULT_CONFIG_FILE = builtin_config_dir / "mini.yaml"
MAX_DIFF_CHARS = 2_000_000


def _task_preview(content: object) -> str:
    """Normalize structured UserInput / text payloads into a display string."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, dict):
        text = content.get("text")
        return text if isinstance(text, str) else json.dumps(content, ensure_ascii=False)
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str) and item:
                parts.append(item)
            elif isinstance(item, dict):
                text = item.get("text")
                if isinstance(text, str) and text:
                    parts.append(text)
        return "\n".join(parts)
    return str(content)


class CreateRunRequest(BaseModel):
    task: str = Field(min_length=1)
    cwd: str = Field(min_length=1)
    model_name: str | None = None
    mode: Literal["confirm", "yolo"] = "confirm"
    agent_profile: Literal["default", "codex"] = "default"
    cost_limit: float | None = None
    config_specs: list[str] = []


class DecisionRequest(BaseModel):
    request_id: str
    decision: Literal["approve", "reject"]
    comment: str = ""
    scope: Literal["once", "turn", "thread"] = "once"


class ContinueRunRequest(BaseModel):
    task: str = Field(min_length=1)


class CommandRequest(BaseModel):
    command: Literal["/plan", "/work"]


def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(cwd), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def workspace_diff(cwd: Path) -> dict:
    if _git(cwd, "rev-parse", "--is-inside-work-tree").returncode != 0:
        return {"available": False, "patch": "", "files": [], "dirty": False, "truncated": False}

    status_result = _git(cwd, "status", "--porcelain=v1")
    files = [
        {"status": line[:2].strip() or "M", "path": line[3:]}
        for line in status_result.stdout.splitlines()
        if len(line) >= 4
    ]
    if _git(cwd, "rev-parse", "--verify", "HEAD").returncode == 0:
        patch = _git(cwd, "diff", "HEAD", "--no-ext-diff", "--no-color").stdout
    else:
        patch = _git(cwd, "diff", "--no-ext-diff", "--no-color").stdout
        patch += _git(cwd, "diff", "--cached", "--no-ext-diff", "--no-color").stdout

    untracked = _git(cwd, "ls-files", "--others", "--exclude-standard", "-z").stdout.split("\0")
    for relative_path in filter(None, untracked):
        path = cwd / relative_path
        try:
            content = path.read_bytes()
        except FileNotFoundError:
            continue
        if b"\0" in content:
            patch += f"Binary file b/{relative_path} is untracked\n"
            continue
        text = content.decode("utf-8", errors="replace").splitlines(keepends=True)
        patch += "".join(difflib.unified_diff([], text, fromfile="/dev/null", tofile=f"b/{relative_path}", n=3))

    truncated = len(patch) > MAX_DIFF_CHARS
    return {
        "available": True,
        "patch": patch[:MAX_DIFF_CHARS],
        "files": files,
        "dirty": bool(files),
        "truncated": truncated,
    }


class ThreadRunManager:
    """HTTP/SSE facade over the same configured_manager stack as TUI."""

    def __init__(self, storage_dir: Path | None = None, cwd: Path | None = None):
        self.home = Path(storage_dir or default_home())
        self.home.mkdir(parents=True, exist_ok=True)
        self.storage_dir = self.home
        self.manager = configured_manager(self.home, Path(cwd or Path.cwd()), interactive_approvals=False)
        self.store = self.manager.store

    def start(self, request: CreateRunRequest) -> dict:
        cwd = Path(request.cwd).expanduser().resolve()
        if not cwd.is_dir():
            raise ValueError(f"Working directory does not exist: {cwd}")
        thread = self.manager.create_thread(
            cwd,
            name=request.task[:80],
            model=request.model_name or "",
            permission_profile="danger-full-access" if request.mode == "yolo" else "workspace-write",
        )
        self.manager.start_turn(thread.id, request.task, background=True)
        return self._summary(thread.id)

    def continue_run(self, run_id: str, task: str) -> dict:
        if self.store.active_turn(run_id):
            raise RuntimeError("Thread already has an active turn")
        self.manager.start_turn(run_id, task, background=True)
        return self._summary(run_id)

    def _pending_approval(self, thread_id: str) -> dict | None:
        if not self.manager.approvals:
            return None
        pending = self.manager.approvals.pending(thread_id)
        if not pending:
            return None
        item = pending[0]
        return {"id": item["id"], "commands": item.get("commands") or [item.get("tool", "")]}

    def _summary(self, thread_id: str) -> dict:
        thread = self.store.get_thread(thread_id)
        turns = self.store.turns(thread_id)
        turn = turns[-1] if turns else None
        pending = self._pending_approval(thread_id)
        if pending:
            status = "waiting_approval"
        elif thread.status == ThreadStatus.RUNNING:
            status = "running"
        elif turn:
            terminal_event = next(
                (
                    event
                    for event in reversed(self.store.events(thread_id, turn_id=turn.id))
                    if event.type.startswith("turn/") and event.type != "turn/started"
                ),
                None,
            )
            status = terminal_event.type.removeprefix("turn/") if terminal_event else "running"
        else:
            status = "idle"
        first_input = next(
            (
                event.data["item"].get("content", "")
                for event in self.store.events(thread_id)
                if event.type == "item/created" and event.data.get("item", {}).get("type") == "user_message"
            ),
            "",
        )
        return {
            "id": thread.id,
            "task": _task_preview(first_input),
            "cwd": thread.cwd,
            "model_name": thread.model,
            "mode": "yolo" if thread.permission_profile == "danger-full-access" else "confirm",
            "agent_profile": "codex",
            "status": status,
            "started_at": turn.started_at if turn else thread.created_at,
            "ended_at": turn.ended_at if turn else None,
            "steps": (turn.usage.get("modelCalls", 0) if turn else 0),
            "cost": (turn.usage.get("cost", 0.0) if turn else 0.0),
            "error": turn.error if turn else "",
            "initial_dirty": False,
            "approval": pending,
            "last_event_id": thread.last_seq,
        }

    def decide(self, run_id: str, request: DecisionRequest) -> dict:
        if not self.manager.approvals:
            raise RuntimeError("This server has no pending approval host")
        self.manager.approvals.resolve(request.request_id, request.decision, request.scope, request.comment)
        return self._summary(run_id)

    def stop(self, run_id: str) -> dict:
        if self.manager.approvals:
            self.manager.approvals.cancel_thread(run_id)
        if turn := self.store.active_turn(run_id):
            self.manager.interrupt_turn(run_id, turn.id)
        return self._summary(run_id)

    def command(self, run_id: str, request: CommandRequest) -> dict:
        agent = self.manager.executor.get_agent(run_id) if hasattr(self.manager.executor, "get_agent") else None
        if agent is None or not hasattr(agent, "handle_command") or not agent.handle_command(request.command):
            raise RuntimeError("This run does not support Codex commands")
        self.store.append_event("client/command", run_id, {"command": request.command})
        return self._summary(run_id)

    def snapshot(self, run_id: str) -> dict:
        resumed = self.manager.read_thread(run_id, include_turns=True, include_items=True)
        resumed["events"] = [event.to_dict() for event in self.store.events(run_id)]
        state = ThreadViewState()
        state.load_resume(resumed)

        def _message_content(item) -> str:
            value = item.content or item.summary or item.output or getattr(item, "text", "") or ""
            if isinstance(value, list):
                parts: list[str] = []
                for entry in value:
                    if isinstance(entry, str) and entry:
                        parts.append(entry)
                    elif isinstance(entry, dict):
                        text = entry.get("text")
                        if isinstance(text, str) and text:
                            parts.append(text)
                return "\n".join(parts)
            return value if isinstance(value, str) else str(value or "")

        return {
            "run": self._summary(run_id),
            "messages": [
                {
                    "message": item.to_dict()
                    | {
                        "role": "assistant"
                        if item.type == "assistant_message"
                        else "user"
                        if item.type == "user_message"
                        else item.type
                    },
                    "content": _message_content(item),
                }
                for item in state.visible_items()
            ],
        }

    def events_after(self, run_id: str, sequence: int) -> list[dict]:
        return [event.to_dict() for event in self.store.events(run_id, after=sequence)]

    def is_done(self, run_id: str) -> bool:
        if self._pending_approval(run_id):
            return False
        return self.store.active_turn(run_id) is None and bool(self.store.turns(run_id))

    def list_runs(self) -> list[dict]:
        return [self._summary(thread["id"]) for thread in self.manager.list_threads(archived=None)]

    def get_run(self, run_id: str) -> dict:
        return self.manager.read_thread(run_id, include_turns=True, include_items=True)

    def get_diff(self, run_id: str) -> dict:
        return workspace_diff(Path(self.store.get_thread(run_id).cwd))


def _format_sse(event: dict) -> str:
    return f"id: {event['seq']}\nevent: {event['type']}\ndata: {json.dumps(event)}\n\n"


FRONTEND_DIST = Path(__file__).resolve().parents[3] / "frontend" / "dist"


def create_api(run_manager: ThreadRunManager, frontend_dist: Path | None = None) -> FastAPI:
    web_api = FastAPI(title="HekGemi Workbench")
    rpc_server = AppServer(run_manager.manager)
    web_api.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:5174",
            "http://127.0.0.1:5174",
            "tauri://localhost",
            "http://tauri.localhost",
        ],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @web_api.post("/api/rpc")
    def json_rpc(request: dict) -> dict:
        return rpc_server.handle(request) or {}

    @web_api.get("/api/config")
    def get_web_config() -> dict:
        try:
            result = rpc_server.dispatch("config/read", {})
            config = result.get("config") or {}
            model = config.get("model") or {}
            agent = config.get("agent") or {}
            return {
                "cwd": result.get("cwd") or str(Path.cwd()),
                "model_name": str(model.get("model_name") or os.getenv("MSWEA_MODEL_NAME", "")),
                "mode": "confirm",
                "agent_profile": "codex",
                "cost_limit": float(agent.get("cost_limit") or 3.0),
                "config_specs": [],
            }
        except Exception:
            config = get_config_from_spec(DEFAULT_CONFIG_FILE)
            return {
                "cwd": str(Path.cwd()),
                "model_name": os.getenv("MSWEA_MODEL_NAME", ""),
                "mode": config.get("agent", {}).get("mode", "confirm"),
                "agent_profile": "codex",
                "cost_limit": config.get("agent", {}).get("cost_limit", 3.0),
                "config_specs": [],
            }

    @web_api.post("/api/runs", status_code=201)
    def create_run(request: CreateRunRequest) -> dict:
        try:
            return run_manager.start(request)
        except RuntimeError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        except (ValueError, FileNotFoundError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @web_api.post("/api/runs/{run_id}/turns", status_code=201)
    def continue_run(run_id: str, request: ContinueRunRequest) -> dict:
        try:
            return run_manager.continue_run(run_id, request.task)
        except KeyError as error:
            raise HTTPException(status_code=404, detail="Run not found") from error
        except RuntimeError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error

    @web_api.get("/api/runs")
    def list_runs() -> list[dict]:
        return run_manager.list_runs()

    @web_api.get("/api/runs/{run_id}")
    def get_run(run_id: str) -> dict:
        try:
            return run_manager.get_run(run_id)
        except KeyError as error:
            raise HTTPException(status_code=404, detail="Run not found") from error

    @web_api.get("/api/runs/{run_id}/diff")
    def get_run_diff(run_id: str) -> dict:
        try:
            return run_manager.get_diff(run_id)
        except KeyError as error:
            raise HTTPException(status_code=404, detail="Run not found") from error

    @web_api.post("/api/runs/{run_id}/decision")
    def decide_run(run_id: str, request: DecisionRequest) -> dict:
        try:
            return run_manager.decide(run_id, request)
        except KeyError as error:
            raise HTTPException(status_code=404, detail="Run not found") from error
        except RuntimeError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error

    @web_api.post("/api/runs/{run_id}/stop")
    def stop_run(run_id: str) -> dict:
        try:
            return run_manager.stop(run_id)
        except KeyError as error:
            raise HTTPException(status_code=404, detail="Run not found") from error

    @web_api.post("/api/runs/{run_id}/command")
    def command_run(run_id: str, request: CommandRequest) -> dict:
        try:
            return run_manager.command(run_id, request)
        except KeyError as error:
            raise HTTPException(status_code=404, detail="Run not found") from error
        except RuntimeError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error

    @web_api.get("/api/runs/{run_id}/events")
    async def stream_run_events(run_id: str, last_event_id: str | None = Header(None)) -> StreamingResponse:
        try:
            snapshot = run_manager.snapshot(run_id)
        except KeyError as error:
            raise HTTPException(status_code=404, detail="Run not found") from error
        try:
            sequence = int(last_event_id or 0)
        except ValueError:
            sequence = 0

        async def event_stream():
            snapshot_event = {
                "seq": snapshot["run"]["last_event_id"],
                "type": "snapshot",
                "timestamp": time.time(),
                "data": snapshot,
            }
            yield _format_sse(snapshot_event)
            last_keepalive = time.time()
            cursor = max(sequence, snapshot_event["seq"])
            while True:
                events = run_manager.events_after(run_id, cursor)
                for event in events:
                    cursor = event["seq"]
                    yield _format_sse(event)
                if run_manager.is_done(run_id) and not run_manager.events_after(run_id, cursor):
                    break
                if time.time() - last_keepalive >= 15:
                    yield ": keepalive\n\n"
                    last_keepalive = time.time()
                await asyncio.sleep(0.2)

        return StreamingResponse(
            event_stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    if frontend_dist and frontend_dist.is_dir():
        web_api.mount("/", StaticFiles(directory=frontend_dist, html=True), name="frontend")
    else:

        @web_api.get("/")
        def root() -> dict:
            return {"name": "HekGemi Workbench", "frontend": "Run npm build in frontend/ to serve the UI."}

    return web_api


manager = ThreadRunManager(default_home())
api = create_api(manager, FRONTEND_DIST)

cli = typer.Typer(rich_markup_mode="rich", add_completion=False)


@cli.command()
def main(
    host: str = typer.Option("127.0.0.1", help="Address to bind. Exposing this API allows local command execution."),
    port: int = typer.Option(8000, help="Port to bind."),
    reload: bool = typer.Option(False, help="Reload the server when source files change."),
) -> None:
    if host not in {"127.0.0.1", "localhost", "::1"}:
        typer.echo("Warning: mini-web has no authentication and can execute local commands.", err=True)
    from minisweagent.control_plane import register_control_plane

    # Protect mini-web and the usual Vite UI port from agent self-kill.
    register_control_plane(ports={port, 5173}, pids={os.getpid()})
    uvicorn.run("minisweagent.run.web:api", host=host, port=port, reload=reload)


if __name__ == "__main__":
    cli()
