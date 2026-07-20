"""Local web workbench for mini-SWE-agent."""

import asyncio
import difflib
import json
import os
import subprocess
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal
from uuid import uuid4

import typer
import uvicorn
from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from minisweagent import global_config_dir
from minisweagent.agents import get_agent_class
from minisweagent.agents.web import ApprovalGate, WebAgent
from minisweagent.config import builtin_config_dir, get_config_from_spec
from minisweagent.environments import get_environment
from minisweagent.models import get_model
from minisweagent.models.utils.content_string import get_content_string
from minisweagent.utils.serialize import UNSET, recursive_merge

DEFAULT_CONFIG_FILE = builtin_config_dir / "mini.yaml"
ACTIVE_STATUSES = {"running", "waiting_approval", "stopping"}
FINAL_STATUSES = {"completed", "failed", "cancelled", "interrupted"}
MAX_DIFF_CHARS = 2_000_000


class CreateRunRequest(BaseModel):
    task: str = Field(min_length=1)
    cwd: str = Field(min_length=1)
    model_name: str | None = None
    mode: Literal["confirm", "yolo"] = "confirm"
    cost_limit: float | None = None
    config_specs: list[str] = []


class DecisionRequest(BaseModel):
    request_id: str
    decision: Literal["approve", "reject"]
    comment: str = ""


@dataclass
class RunRecord:
    id: str
    task: str
    cwd: Path
    mode: Literal["confirm", "yolo"]
    status: str
    started_at: float
    trajectory_path: Path
    patch_path: Path
    metadata: dict
    model_name: str = ""
    ended_at: float | None = None
    error: str = ""
    events: list[dict] = field(default_factory=list)
    event_condition: threading.Condition = field(default_factory=threading.Condition, repr=False)
    approval_gate: ApprovalGate = field(default_factory=ApprovalGate, repr=False)
    agent: WebAgent | None = field(default=None, repr=False)

    def emit(self, event_type: str, data: dict) -> dict:
        with self.event_condition:
            event = {
                "seq": len(self.events) + 1,
                "type": event_type,
                "timestamp": time.time(),
                "data": data,
            }
            self.events.append(event)
            self.event_condition.notify_all()
            return event

    def summary(self) -> dict:
        pending = self.approval_gate.pending
        return {
            "id": self.id,
            "task": self.task,
            "cwd": str(self.cwd),
            "model_name": self.model_name,
            "mode": self.mode,
            "status": self.status,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
            "steps": self.agent.n_calls if self.agent else 0,
            "cost": self.agent.cost if self.agent else 0.0,
            "error": self.error,
            "initial_dirty": self.metadata.get("initial_dirty", False),
            "approval": asdict(pending) if pending else None,
            "last_event_id": len(self.events),
        }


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
        patch += "".join(
            difflib.unified_diff([], text, fromfile="/dev/null", tofile=f"b/{relative_path}", n=3)
        )

    truncated = len(patch) > MAX_DIFF_CHARS
    return {
        "available": True,
        "patch": patch[:MAX_DIFF_CHARS],
        "files": files,
        "dirty": bool(files),
        "truncated": truncated,
    }


class RunManager:
    def __init__(self, storage_dir: Path):
        self.storage_dir = storage_dir
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self._records: dict[str, RunRecord] = {}
        self._lock = threading.Lock()

    def _active_record(self) -> RunRecord | None:
        return next((record for record in self._records.values() if record.status in ACTIVE_STATUSES), None)

    def start(self, request: CreateRunRequest) -> dict:
        cwd = Path(request.cwd).expanduser().resolve()
        if not cwd.is_dir():
            raise ValueError(f"Working directory does not exist: {cwd}")
        with self._lock:
            if self._active_record():
                raise RuntimeError("Another run is already active")

            run_id = uuid4().hex
            initial_diff = workspace_diff(cwd)
            metadata = {
                "id": run_id,
                "task": request.task,
                "cwd": str(cwd),
                "mode": request.mode,
                "status": "running",
                "started_at": time.time(),
                "ended_at": None,
                "initial_dirty": initial_diff["dirty"],
                "initial_files": initial_diff["files"],
            }
            record = RunRecord(
                id=run_id,
                task=request.task,
                cwd=cwd,
                mode=request.mode,
                status="running",
                started_at=metadata["started_at"],
                trajectory_path=self.storage_dir / f"{run_id}.traj.json",
                patch_path=self.storage_dir / f"{run_id}.patch",
                metadata=metadata,
            )
            record.agent = self._build_agent(record, request)
            self._records[run_id] = record

        record.emit("status", record.summary())
        threading.Thread(target=self._run, args=(record,), daemon=True, name=f"mini-web-{run_id[:8]}").start()
        return record.summary()

    def _build_agent(self, record: RunRecord, request: CreateRunRequest) -> WebAgent:
        configs = [get_config_from_spec(DEFAULT_CONFIG_FILE)]
        configs.extend(get_config_from_spec(spec) for spec in request.config_specs if spec.strip())
        configs.append(
            {
                "agent": {
                    "agent_class": "web",
                    "mode": request.mode,
                    "cost_limit": request.cost_limit if request.cost_limit is not None else UNSET,
                    "output_path": record.trajectory_path,
                },
                "model": {"model_name": request.model_name or UNSET},
                "environment": {"environment_class": "local", "cwd": str(record.cwd)},
            }
        )
        config = recursive_merge(*configs)
        model = get_model(config=config.get("model", {}))
        env = get_environment(config.get("environment", {}), default_type="local")
        agent_config = dict(config.get("agent", {}))
        agent_config.pop("agent_class", None)
        record.model_name = getattr(model.config, "model_name", request.model_name or "")

        def event_sink(event_type: str, data: dict) -> None:
            if event_type == "approval_required":
                self._set_status(record, "waiting_approval")
            record.emit(event_type, data)

        return get_agent_class("web")(
            model,
            env,
            event_sink=event_sink,
            approval_gate=record.approval_gate,
            run_metadata=record.metadata,
            **agent_config,
        )

    def _set_status(self, record: RunRecord, status: str) -> None:
        record.status = status
        record.metadata["status"] = status
        record.emit("status", record.summary())

    def _run(self, record: RunRecord) -> None:
        assert record.agent is not None
        try:
            info = record.agent.run(record.task)
            exit_status = info.get("exit_status", "")
            if exit_status == "Submitted":
                final_status = "completed"
            elif exit_status == "Cancelled":
                final_status = "cancelled"
            else:
                record.error = exit_status or "Agent stopped without a submission"
                final_status = "failed"
        except Exception as error:
            record.error = str(error) or type(error).__name__
            record.emit("error", {"message": record.error, "type": type(error).__name__})
            final_status = "failed"

        record.ended_at = time.time()
        record.metadata["ended_at"] = record.ended_at
        self._set_status(record, final_status)
        diff = workspace_diff(record.cwd)
        record.patch_path.write_text(diff["patch"], encoding="utf-8")
        record.metadata |= {
            "final_files": diff["files"],
            "final_dirty": diff["dirty"],
            "diff_truncated": diff["truncated"],
        }
        record.agent.save(record.trajectory_path)
        record.emit("done", record.summary())

    def decide(self, run_id: str, request: DecisionRequest) -> dict:
        record = self._record(run_id)
        if record.status != "waiting_approval":
            raise RuntimeError("Run is not waiting for approval")
        if not record.approval_gate.decide(request.request_id, request.decision, request.comment):
            raise RuntimeError("Approval request is no longer pending")
        self._set_status(record, "running")
        return record.summary()

    def stop(self, run_id: str) -> dict:
        record = self._record(run_id)
        if record.status in FINAL_STATUSES:
            return record.summary()
        record.approval_gate.cancel()
        self._set_status(record, "stopping")
        return record.summary()

    def _record(self, run_id: str) -> RunRecord:
        if run_id not in self._records:
            raise KeyError(run_id)
        return self._records[run_id]

    def snapshot(self, run_id: str) -> dict:
        record = self._record(run_id)
        messages = record.agent.messages if record.agent else []
        return {
            "run": record.summary(),
            "messages": [{"message": message, "content": get_content_string(message)} for message in messages],
        }

    def events_after(self, run_id: str, sequence: int) -> list[dict]:
        return [event for event in self._record(run_id).events if event["seq"] > sequence]

    def is_done(self, run_id: str) -> bool:
        return any(event["type"] == "done" for event in self._record(run_id).events)

    def list_runs(self) -> list[dict]:
        runs: dict[str, dict] = {}
        for path in self.storage_dir.glob("*.traj.json"):
            run_id = path.name.removesuffix(".traj.json")
            if run_id in self._records:
                continue
            data = json.loads(path.read_text(encoding="utf-8"))
            metadata = data.get("info", {}).get("web_run")
            if not metadata:
                continue
            summary = {
                **metadata,
                "model_name": data.get("info", {}).get("config", {}).get("model", {}).get("model_name", ""),
                "steps": data.get("info", {}).get("model_stats", {}).get("api_calls", 0),
                "cost": data.get("info", {}).get("model_stats", {}).get("instance_cost", 0.0),
                "error": "",
                "approval": None,
                "last_event_id": 0,
            }
            if summary.get("status") in ACTIVE_STATUSES:
                summary["status"] = "interrupted"
            runs[metadata["id"]] = summary
        runs.update({run_id: record.summary() for run_id, record in self._records.items()})
        return sorted(runs.values(), key=lambda run: run.get("started_at", 0), reverse=True)

    def get_run(self, run_id: str) -> dict:
        if run_id in self._records:
            record = self._records[run_id]
            assert record.agent is not None
            return record.agent.serialize()
        path = self.storage_dir / f"{run_id}.traj.json"
        if not path.is_file():
            raise KeyError(run_id)
        return json.loads(path.read_text(encoding="utf-8"))

    def get_diff(self, run_id: str) -> dict:
        if run_id in self._records and self._records[run_id].status in ACTIVE_STATUSES:
            return workspace_diff(self._records[run_id].cwd)
        trajectory = self.get_run(run_id)
        metadata = trajectory.get("info", {}).get("web_run", {})
        patch_path = self.storage_dir / f"{run_id}.patch"
        return {
            "available": patch_path.is_file(),
            "patch": patch_path.read_text(encoding="utf-8") if patch_path.is_file() else "",
            "files": metadata.get("final_files", []),
            "dirty": metadata.get("final_dirty", False),
            "truncated": metadata.get("diff_truncated", False),
        }


def _format_sse(event: dict) -> str:
    return f'id: {event["seq"]}\nevent: {event["type"]}\ndata: {json.dumps(event)}\n\n'


FRONTEND_DIST = Path(__file__).resolve().parents[3] / "frontend" / "dist"


def create_api(run_manager: RunManager, frontend_dist: Path | None = None) -> FastAPI:
    web_api = FastAPI(title="mini-SWE-agent Workbench")
    web_api.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @web_api.get("/api/config")
    def get_web_config() -> dict:
        config = get_config_from_spec(DEFAULT_CONFIG_FILE)
        return {
            "cwd": str(Path.cwd()),
            "model_name": os.getenv("MSWEA_MODEL_NAME", ""),
            "mode": config.get("agent", {}).get("mode", "confirm"),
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
            return {"name": "mini-SWE-agent Workbench", "frontend": "Run npm build in frontend/ to serve the UI."}
    return web_api


manager = RunManager(global_config_dir / "web" / "runs")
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
    uvicorn.run("minisweagent.run.web:api", host=host, port=port, reload=reload)


if __name__ == "__main__":
    cli()
