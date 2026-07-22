"""Canonical thread, turn and item contracts for the HekGemi app server."""

import secrets
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any

from minisweagent.runtime.protocol_v2 import EventType

_id_lock = threading.Lock()
_last_milliseconds = 0
_last_random = 0


def new_id() -> str:
    """Return a time-sortable UUIDv7 without requiring Python 3.12."""
    global _last_milliseconds, _last_random
    with _id_lock:
        milliseconds = int(time.time() * 1000) & ((1 << 48) - 1)
        if milliseconds > _last_milliseconds:
            random = secrets.randbits(74)
        else:
            milliseconds = _last_milliseconds
            random = (_last_random + 1) & ((1 << 74) - 1)
            if random == 0:
                milliseconds = (_last_milliseconds + 1) & ((1 << 48) - 1)
        _last_milliseconds, _last_random = milliseconds, random
    value = milliseconds << 80
    value |= 0x7 << 76
    value |= ((random >> 62) & 0xFFF) << 64
    value |= 0b10 << 62
    value |= random & ((1 << 62) - 1)
    return str(uuid.UUID(int=value))


class ThreadStatus(str, Enum):
    IDLE = "idle"
    RUNNING = "running"
    CLOSED = "closed"


class TurnStatus(str, Enum):
    RUNNING = "running"
    COMPLETED = "completed"
    INTERRUPTED = "interrupted"
    FAILED = "failed"
    LIMITED = "limited"


class TurnKind(str, Enum):
    REGULAR = "regular"
    REVIEW = "review"
    COMPACT = "compact"


@dataclass(frozen=True)
class Thread:
    id: str
    cwd: str
    status: ThreadStatus = ThreadStatus.IDLE
    name: str = ""
    goal: str = ""
    model: str = ""
    permission_profile: str = "workspace-write"
    approval_policy: str = "on-request"
    network_access: bool = False
    reasoning_effort: str = ""
    reasoning_summary: str = ""
    service_tier: str | None = None
    personality: str = ""
    collaboration_mode: str = "default"
    developer_instructions: str = ""
    additional_context: dict[str, Any] = field(default_factory=dict)
    git_info: dict[str, Any] = field(default_factory=dict)
    parent_thread_id: str | None = None
    forked_from_id: str | None = None
    archived: bool = False
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    last_seq: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self) | {"status": self.status.value}


@dataclass(frozen=True)
class Turn:
    id: str
    thread_id: str
    kind: TurnKind = TurnKind.REGULAR
    context: dict[str, Any] = field(default_factory=dict)
    status: TurnStatus = TurnStatus.RUNNING
    started_at: float = field(default_factory=time.time)
    ended_at: float | None = None
    usage: dict[str, Any] = field(default_factory=dict)
    error: str = ""
    final_output: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self) | {"kind": self.kind.value, "status": self.status.value}


@dataclass(frozen=True)
class Event:
    id: str
    thread_id: str
    seq: int
    type: EventType
    timestamp: float
    data: dict[str, Any]
    turn_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
