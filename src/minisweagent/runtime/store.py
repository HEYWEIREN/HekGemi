"""SQLite metadata and append-only JSONL rollouts for HekGemi threads."""

import json
import os
import sqlite3
import threading
import time
from collections.abc import Callable
from enum import Enum
from pathlib import Path
from typing import Any

from minisweagent.codex_input import UserInputValue, normalize_user_input
from minisweagent.runtime.types import Event, Thread, ThreadStatus, Turn, TurnKind, TurnStatus, new_id
from minisweagent.workspace_fs import repair_path_encoding


class ThreadStore:
    schema_version = 4

    def __init__(self, root: Path):
        self.root = root.expanduser().resolve()
        self.rollouts = self.root / "rollouts"
        self.rollouts.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._listeners: list[Callable[[Event], None]] = []
        self.db = sqlite3.connect(self.root / "state.sqlite3", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.execute("PRAGMA journal_mode = WAL")
        self._create_schema()
        self._reconcile_rollouts()

    def close(self) -> None:
        self.db.close()

    def subscribe(self, listener: Callable[[Event], None]) -> None:
        self._listeners.append(listener)

    def _create_schema(self) -> None:
        self.db.executescript(
            """
            CREATE TABLE IF NOT EXISTS schema_meta (
                version INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS threads (
                id TEXT PRIMARY KEY,
                cwd TEXT NOT NULL,
                status TEXT NOT NULL,
                name TEXT NOT NULL,
                goal TEXT NOT NULL,
                model TEXT NOT NULL,
                permission_profile TEXT NOT NULL,
                approval_policy TEXT NOT NULL DEFAULT 'on-request',
                network_access INTEGER NOT NULL DEFAULT 0,
                reasoning_effort TEXT NOT NULL DEFAULT '',
                reasoning_summary TEXT NOT NULL DEFAULT '',
                service_tier TEXT,
                personality TEXT NOT NULL DEFAULT '',
                collaboration_mode TEXT NOT NULL DEFAULT 'default',
                developer_instructions TEXT NOT NULL DEFAULT '',
                additional_context TEXT NOT NULL DEFAULT '{}',
                git_info TEXT NOT NULL,
                parent_thread_id TEXT,
                forked_from_id TEXT,
                archived INTEGER NOT NULL,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL,
                last_seq INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS turns (
                id TEXT PRIMARY KEY,
                thread_id TEXT NOT NULL REFERENCES threads(id) ON DELETE CASCADE,
                kind TEXT NOT NULL DEFAULT 'regular',
                context TEXT NOT NULL DEFAULT '{}',
                status TEXT NOT NULL,
                started_at REAL NOT NULL,
                ended_at REAL,
                usage TEXT NOT NULL,
                error TEXT NOT NULL,
                final_output TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS turns_thread_started ON turns(thread_id, started_at);
            CREATE TABLE IF NOT EXISTS events (
                id TEXT PRIMARY KEY,
                thread_id TEXT NOT NULL REFERENCES threads(id) ON DELETE CASCADE,
                turn_id TEXT,
                seq INTEGER NOT NULL,
                type TEXT NOT NULL,
                timestamp REAL NOT NULL,
                data TEXT NOT NULL,
                UNIQUE(thread_id, seq)
            );
            CREATE INDEX IF NOT EXISTS events_thread_seq ON events(thread_id, seq);
            """
        )
        row = self.db.execute("SELECT version FROM schema_meta LIMIT 1").fetchone()
        version = row["version"] if row else self.schema_version
        if row is None:
            self.db.execute("INSERT INTO schema_meta(version) VALUES (?)", (self.schema_version,))
        if version == 1:
            if "kind" not in {column["name"] for column in self.db.execute("PRAGMA table_info(turns)")}:
                self.db.execute("ALTER TABLE turns ADD COLUMN kind TEXT NOT NULL DEFAULT 'regular'")
            version = 2
        if version == 2:
            thread_columns = {
                "approval_policy": "TEXT NOT NULL DEFAULT 'on-request'",
                "network_access": "INTEGER NOT NULL DEFAULT 0",
                "reasoning_effort": "TEXT NOT NULL DEFAULT ''",
                "reasoning_summary": "TEXT NOT NULL DEFAULT ''",
                "service_tier": "TEXT",
                "personality": "TEXT NOT NULL DEFAULT ''",
                "collaboration_mode": "TEXT NOT NULL DEFAULT 'default'",
                "developer_instructions": "TEXT NOT NULL DEFAULT ''",
                "additional_context": "TEXT NOT NULL DEFAULT '{}'",
            }
            existing = {column["name"] for column in self.db.execute("PRAGMA table_info(threads)")}
            for name, definition in thread_columns.items():
                if name not in existing:
                    self.db.execute(f"ALTER TABLE threads ADD COLUMN {name} {definition}")
            if "context" not in {column["name"] for column in self.db.execute("PRAGMA table_info(turns)")}:
                self.db.execute("ALTER TABLE turns ADD COLUMN context TEXT NOT NULL DEFAULT '{}'")
            version = 3
        if version == 3:
            if "additional_context" not in {
                column["name"] for column in self.db.execute("PRAGMA table_info(threads)")
            }:
                self.db.execute("ALTER TABLE threads ADD COLUMN additional_context TEXT NOT NULL DEFAULT '{}'")
            version = 4
        if version != self.schema_version:
            raise RuntimeError(f"Unsupported HekGemi database schema: {version}")
        self.db.execute("UPDATE schema_meta SET version = ?", (self.schema_version,))
        self.db.commit()

    def _reconcile_rollouts(self) -> None:
        with self._lock:
            for path in self.rollouts.glob("*.jsonl"):
                thread_id = path.stem
                if self.db.execute("SELECT 1 FROM threads WHERE id = ?", (thread_id,)).fetchone() is None:
                    continue
                lines = path.read_text(encoding="utf-8").splitlines()
                for number, line in enumerate(lines, 1):
                    if not line:
                        continue
                    try:
                        event = Event(**json.loads(line))
                    except (json.JSONDecodeError, TypeError):
                        if number == len(lines):
                            break
                        raise RuntimeError(f"Corrupt rollout event in {path}:{number}")
                    self.db.execute(
                        "INSERT OR IGNORE INTO events VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (
                            event.id,
                            event.thread_id,
                            event.turn_id,
                            event.seq,
                            event.type,
                            event.timestamp,
                            json.dumps(event.data, ensure_ascii=False),
                        ),
                    )
                maximum = self.db.execute(
                    "SELECT COALESCE(MAX(seq), 0) AS value FROM events WHERE thread_id = ?", (thread_id,)
                ).fetchone()["value"]
                self.db.execute("UPDATE threads SET last_seq = MAX(last_seq, ?) WHERE id = ?", (maximum, thread_id))
            self.db.commit()

    def create_thread(
        self,
        cwd: Path,
        *,
        name: str = "",
        model: str = "",
        permission_profile: str = "workspace-write",
        approval_policy: str = "on-request",
        network_access: bool = False,
        reasoning_effort: str = "",
        reasoning_summary: str = "",
        service_tier: str | None = None,
        personality: str = "",
        collaboration_mode: str = "default",
        developer_instructions: str = "",
        additional_context: dict[str, Any] | None = None,
        git_info: dict[str, Any] | None = None,
        parent_thread_id: str | None = None,
        forked_from_id: str | None = None,
    ) -> Thread:
        cwd = Path(repair_path_encoding(str(cwd))).expanduser().resolve()
        if not cwd.is_dir():
            raise ValueError(f"Working directory does not exist: {cwd}")
        thread = Thread(
            new_id(),
            str(cwd),
            name=name,
            model=model,
            permission_profile=permission_profile,
            approval_policy=approval_policy,
            network_access=network_access,
            reasoning_effort=reasoning_effort,
            reasoning_summary=reasoning_summary,
            service_tier=service_tier,
            personality=personality,
            collaboration_mode=collaboration_mode,
            developer_instructions=developer_instructions,
            additional_context=additional_context or {},
            git_info=git_info or {},
            parent_thread_id=parent_thread_id,
            forked_from_id=forked_from_id,
        )
        with self._lock:
            self.db.execute(
                """INSERT INTO threads
                (id, cwd, status, name, goal, model, permission_profile, approval_policy,
                 network_access, reasoning_effort, reasoning_summary, service_tier, personality,
                 collaboration_mode, developer_instructions, additional_context, git_info,
                 parent_thread_id, forked_from_id, archived, created_at, updated_at, last_seq)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    thread.id,
                    thread.cwd,
                    thread.status.value,
                    thread.name,
                    thread.goal,
                    thread.model,
                    thread.permission_profile,
                    thread.approval_policy,
                    int(thread.network_access),
                    thread.reasoning_effort,
                    thread.reasoning_summary,
                    thread.service_tier,
                    thread.personality,
                    thread.collaboration_mode,
                    thread.developer_instructions,
                    json.dumps(thread.additional_context),
                    json.dumps(thread.git_info),
                    thread.parent_thread_id,
                    thread.forked_from_id,
                    int(thread.archived),
                    thread.created_at,
                    thread.updated_at,
                    thread.last_seq,
                ),
            )
            self.db.commit()
            self.append_event("thread/started", thread.id, {"thread": thread.to_dict()})
        return self.get_thread(thread.id)

    def get_thread(self, thread_id: str) -> Thread:
        with self._lock:
            row = self.db.execute("SELECT * FROM threads WHERE id = ?", (thread_id,)).fetchone()
            if row is None:
                raise KeyError(thread_id)
            return Thread(
                id=row["id"],
                cwd=row["cwd"],
                status=ThreadStatus(row["status"]),
                name=row["name"],
                goal=row["goal"],
                model=row["model"],
                permission_profile=row["permission_profile"],
                approval_policy=row["approval_policy"],
                network_access=bool(row["network_access"]),
                reasoning_effort=row["reasoning_effort"],
                reasoning_summary=row["reasoning_summary"],
                service_tier=row["service_tier"],
                personality=row["personality"],
                collaboration_mode=row["collaboration_mode"],
                developer_instructions=row["developer_instructions"],
                additional_context=json.loads(row["additional_context"]),
                git_info=json.loads(row["git_info"]),
                parent_thread_id=row["parent_thread_id"],
                forked_from_id=row["forked_from_id"],
                archived=bool(row["archived"]),
                created_at=row["created_at"],
                updated_at=row["updated_at"],
                last_seq=row["last_seq"],
            )

    def list_threads(self, *, archived: bool | None = False, search: str = "") -> list[Thread]:
        query = "SELECT id FROM threads WHERE 1 = 1"
        arguments: list[Any] = []
        if archived is not None:
            query += " AND archived = ?"
            arguments.append(int(archived))
        if search:
            query += " AND (name LIKE ? OR cwd LIKE ? OR goal LIKE ?)"
            arguments.extend([f"%{search}%"] * 3)
        query += " ORDER BY updated_at DESC"
        with self._lock:
            rows = list(self.db.execute(query, arguments))
            return [self.get_thread(row["id"]) for row in rows]

    def turn_context(self, thread_id: str) -> dict[str, Any]:
        thread = self.get_thread(thread_id)
        return {
            "cwd": thread.cwd,
            "model": thread.model,
            "permissionProfile": thread.permission_profile,
            "approvalPolicy": thread.approval_policy,
            "networkAccess": thread.network_access,
            "effort": thread.reasoning_effort or None,
            "summary": thread.reasoning_summary or None,
            "serviceTier": thread.service_tier,
            "personality": thread.personality or None,
            "collaborationMode": thread.collaboration_mode,
            "developerInstructions": thread.developer_instructions or None,
            "additionalContext": thread.additional_context,
        }

    def update_thread(self, thread_id: str, **changes: Any) -> Thread:
        allowed = {
            "name",
            "goal",
            "status",
            "archived",
            "cwd",
            "model",
            "permission_profile",
            "approval_policy",
            "network_access",
            "reasoning_effort",
            "reasoning_summary",
            "service_tier",
            "personality",
            "collaboration_mode",
            "developer_instructions",
            "additional_context",
            "git_info",
        }
        if unknown := changes.keys() - allowed:
            raise ValueError(f"Unknown thread fields: {', '.join(sorted(unknown))}")
        normalized = {}
        for name, value in changes.items():
            if isinstance(value, Enum):
                value = value.value
            if name in {"additional_context", "git_info"}:
                value = json.dumps(value)
            if name == "archived":
                value = int(value)
            normalized[name] = value
        normalized["updated_at"] = time.time()
        assignments = ", ".join(f"{name} = ?" for name in normalized)
        with self._lock:
            if self.db.execute("SELECT 1 FROM threads WHERE id = ?", (thread_id,)).fetchone() is None:
                raise KeyError(thread_id)
            self.db.execute(
                f"UPDATE threads SET {assignments} WHERE id = ?", [*normalized.values(), thread_id]
            )
            self.db.commit()
        return self.get_thread(thread_id)

    def append_event(
        self, event_type: str, thread_id: str, data: dict[str, Any], *, turn_id: str | None = None
    ) -> Event:
        with self._lock:
            thread = self.get_thread(thread_id)
            event = Event(new_id(), thread_id, thread.last_seq + 1, event_type, time.time(), data, turn_id)
            path = self.rollouts / f"{thread_id}.jsonl"
            with path.open("a", encoding="utf-8") as file:
                file.write(json.dumps(event.to_dict(), ensure_ascii=False) + "\n")
                file.flush()
                os.fsync(file.fileno())
            self.db.execute(
                "INSERT INTO events VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    event.id,
                    event.thread_id,
                    event.turn_id,
                    event.seq,
                    event.type,
                    event.timestamp,
                    json.dumps(event.data, ensure_ascii=False),
                ),
            )
            self.db.execute(
                "UPDATE threads SET last_seq = ?, updated_at = ? WHERE id = ?",
                (event.seq, event.timestamp, thread_id),
            )
            self.db.commit()
        for listener in self._listeners:
            listener(event)
        return event

    def events(self, thread_id: str, *, after: int = 0, turn_id: str | None = None) -> list[Event]:
        query = "SELECT * FROM events WHERE thread_id = ? AND seq > ?"
        arguments: list[Any] = [thread_id, after]
        if turn_id:
            query += " AND turn_id = ?"
            arguments.append(turn_id)
        query += " ORDER BY seq"
        with self._lock:
            return [
                Event(
                    row["id"],
                    row["thread_id"],
                    row["seq"],
                    row["type"],
                    row["timestamp"],
                    json.loads(row["data"]),
                    row["turn_id"],
                )
                for row in self.db.execute(query, arguments)
            ]

    def start_turn(
        self,
        thread_id: str,
        user_input: UserInputValue | None,
        *,
        kind: TurnKind = TurnKind.REGULAR,
        turn_options: dict[str, Any] | None = None,
        client_user_message_id: str | None = None,
    ) -> Turn:
        if user_input is not None:
            user_input = normalize_user_input(user_input)
        with self._lock:
            thread = self.get_thread(thread_id)
            if thread.archived or thread.status != ThreadStatus.IDLE:
                raise RuntimeError(f"Thread is not idle: {thread.status.value}")
            context = self.turn_context(thread_id) | (turn_options or {})
            turn = Turn(new_id(), thread_id, kind, context)
            self.db.execute(
                """INSERT INTO turns
                (id, thread_id, kind, context, status, started_at, ended_at, usage, error, final_output)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    turn.id,
                    turn.thread_id,
                    turn.kind.value,
                    json.dumps(turn.context),
                    turn.status.value,
                    turn.started_at,
                    None,
                    "{}",
                    "",
                    "",
                ),
            )
            self.db.execute(
                "UPDATE threads SET status = ?, updated_at = ? WHERE id = ?",
                (ThreadStatus.RUNNING.value, turn.started_at, thread_id),
            )
            self.db.commit()
            self.append_event("turn/started", thread_id, {"turn": turn.to_dict()}, turn_id=turn.id)
            if user_input is not None:
                self.append_event(
                    "item/created",
                    thread_id,
                    {
                        "item": {
                            "id": new_id(),
                            "type": "user_message",
                            "content": user_input,
                            **(
                                {"clientId": client_user_message_id}
                                if client_user_message_id is not None
                                else {}
                            ),
                        }
                    },
                    turn_id=turn.id,
                )
        return turn

    def get_turn(self, turn_id: str) -> Turn:
        with self._lock:
            row = self.db.execute("SELECT * FROM turns WHERE id = ?", (turn_id,)).fetchone()
            if row is None:
                raise KeyError(turn_id)
            return Turn(
                id=row["id"],
                thread_id=row["thread_id"],
                kind=TurnKind(row["kind"]),
                context=json.loads(row["context"]),
                status=TurnStatus(row["status"]),
                started_at=row["started_at"],
                ended_at=row["ended_at"],
                usage=json.loads(row["usage"]),
                error=row["error"],
                final_output=row["final_output"],
            )

    def turns(self, thread_id: str) -> list[Turn]:
        with self._lock:
            rows = list(
                self.db.execute("SELECT id FROM turns WHERE thread_id = ? ORDER BY started_at", (thread_id,))
            )
            return [self.get_turn(row["id"]) for row in rows]

    def finish_turn(
        self,
        turn_id: str,
        status: TurnStatus,
        *,
        final_output: str = "",
        error: str = "",
        usage: dict[str, Any] | None = None,
        create_final_item: bool = True,
    ) -> Turn:
        if status == TurnStatus.RUNNING:
            raise ValueError("A finished turn cannot remain running")
        with self._lock:
            turn = self.get_turn(turn_id)
            if turn.status != TurnStatus.RUNNING:
                return turn
            ended_at = time.time()
            if final_output and create_final_item:
                self.append_event(
                    "item/created",
                    turn.thread_id,
                    {"item": {"id": new_id(), "type": "assistant_message", "content": final_output}},
                    turn_id=turn.id,
                )
            self.db.execute(
                "UPDATE turns SET status = ?, ended_at = ?, usage = ?, error = ?, final_output = ? WHERE id = ?",
                (status.value, ended_at, json.dumps(usage or {}), error, final_output, turn_id),
            )
            self.db.execute(
                "UPDATE threads SET status = ?, updated_at = ? WHERE id = ?",
                (ThreadStatus.IDLE.value, ended_at, turn.thread_id),
            )
            self.db.commit()
            self.append_event(
                f"turn/{status.value}",
                turn.thread_id,
                {
                    "turnId": turn_id,
                    "status": status.value,
                    "finalOutput": final_output,
                    "error": error,
                    "usage": usage or {},
                },
                turn_id=turn_id,
            )
        return self.get_turn(turn_id)

    def active_turn(self, thread_id: str) -> Turn | None:
        with self._lock:
            row = self.db.execute(
                "SELECT id FROM turns WHERE thread_id = ? AND status = ? ORDER BY started_at DESC LIMIT 1",
                (thread_id, TurnStatus.RUNNING.value),
            ).fetchone()
            return self.get_turn(row["id"]) if row else None

    def recover_interrupted(self) -> list[Turn]:
        recovered = []
        with self._lock:
            rows = list(self.db.execute("SELECT id FROM turns WHERE status = ?", (TurnStatus.RUNNING.value,)))
        for row in rows:
            turn = self.get_turn(row["id"])
            open_calls: dict[str, dict[str, Any]] = {}
            for event in self.events(turn.thread_id, turn_id=turn.id):
                call_id = str(event.data.get("callId", ""))
                if event.type == "item/tool_started" and call_id:
                    open_calls[call_id] = event.data
                elif event.type in {"item/tool_completed", "item/tool_interrupted"} and call_id:
                    open_calls.pop(call_id, None)
            for call_id in open_calls:
                self.append_event(
                    "item/tool_interrupted",
                    turn.thread_id,
                    {"callId": call_id, "reason": "process_restarted", "replay": False},
                    turn_id=turn.id,
                )
            recovered.append(
                self.finish_turn(turn.id, TurnStatus.INTERRUPTED, error="HekGemi restarted during the turn")
            )
        return recovered

    def fork_thread(
        self,
        thread_id: str,
        *,
        last_turn_id: str | None = None,
        before_turn_id: str | None = None,
    ) -> Thread:
        if last_turn_id and before_turn_id:
            raise ValueError("Specify either last_turn_id or before_turn_id")
        source = self.get_thread(thread_id)
        turns = self.turns(thread_id)
        target_found = not (last_turn_id or before_turn_id)
        allowed_turn_ids = []
        for turn in turns:
            if turn.id == before_turn_id:
                target_found = True
                break
            if turn.status != TurnStatus.RUNNING:
                allowed_turn_ids.append(turn.id)
            if turn.id == last_turn_id:
                if turn.status == TurnStatus.RUNNING:
                    raise RuntimeError("Cannot fork through a running turn")
                target_found = True
                break
        if not target_found:
            raise ValueError("Fork boundary turn does not belong to the source thread")
        fork = self.create_thread(
            Path(source.cwd),
            name=f"{source.name} (fork)" if source.name else "",
            model=source.model,
            permission_profile=source.permission_profile,
            approval_policy=source.approval_policy,
            network_access=source.network_access,
            reasoning_effort=source.reasoning_effort,
            reasoning_summary=source.reasoning_summary,
            service_tier=source.service_tier,
            personality=source.personality,
            collaboration_mode=source.collaboration_mode,
            developer_instructions=source.developer_instructions,
            additional_context=source.additional_context,
            parent_thread_id=thread_id,
            forked_from_id=thread_id,
        )
        copied_turn_ids = {}
        with self._lock:
            for turn in turns:
                if turn.id not in allowed_turn_ids:
                    continue
                copied_turn_ids[turn.id] = new_id()
                self.db.execute(
                    """INSERT INTO turns
                    (id, thread_id, kind, context, status, started_at, ended_at, usage, error, final_output)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        copied_turn_ids[turn.id],
                        fork.id,
                        turn.kind.value,
                        json.dumps(turn.context),
                        turn.status.value,
                        turn.started_at,
                        turn.ended_at,
                        json.dumps(turn.usage),
                        turn.error,
                        turn.final_output,
                    ),
                )
            self.db.commit()
        for event in self.events(thread_id):
            copy_event = (
                event.type.startswith("item/") and event.type != "item/model_response"
                or event.type.startswith("turn/")
                or event.type
                in {
                    "approval/required",
                    "approval/resolved",
                    "model/call_started",
                    "model/call_completed",
                    "model/call_failed",
                    "agent/checkpoint",
                }
            )
            if event.turn_id in allowed_turn_ids and copy_event:
                self.append_event(
                    event.type,
                    fork.id,
                    event.data | {"forkedFromTurnId": event.turn_id},
                    turn_id=copied_turn_ids[event.turn_id],
                )
        self.update_thread(fork.id, goal=source.goal, git_info=source.git_info)
        self.append_event(
            "thread/forked",
            fork.id,
            {"forkedFromId": thread_id, "lastTurnId": last_turn_id, "beforeTurnId": before_turn_id},
        )
        return self.get_thread(fork.id)

    def delete_thread(self, thread_id: str) -> None:
        with self._lock:
            self.get_thread(thread_id)
            self.db.execute("DELETE FROM threads WHERE id = ?", (thread_id,))
            self.db.commit()
            (self.rollouts / f"{thread_id}.jsonl").unlink(missing_ok=True)

    def integrity(self) -> dict[str, Any]:
        with self._lock:
            result = self.db.execute("PRAGMA integrity_check").fetchone()[0]
            return {
                "database": result,
                "schemaVersion": self.schema_version,
                "threads": self.db.execute("SELECT COUNT(*) FROM threads").fetchone()[0],
                "turns": self.db.execute("SELECT COUNT(*) FROM turns").fetchone()[0],
                "events": self.db.execute("SELECT COUNT(*) FROM events").fetchone()[0],
            }
