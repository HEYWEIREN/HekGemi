"""Append-only session storage for resumable agent runs."""

import json
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class SessionEvent:
    seq: int
    type: str
    timestamp: float
    data: dict[str, Any]


class SessionStore:
    format = "mini-swe-agent-2.0"

    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def events(self) -> list[SessionEvent]:
        if not self.path.is_file():
            return []
        return [SessionEvent(**json.loads(line)) for line in self.path.read_text(encoding="utf-8").splitlines() if line]

    def append(self, event_type: str, data: dict[str, Any]) -> SessionEvent:
        with self._lock:
            event = SessionEvent(len(self.events()) + 1, event_type, time.time(), data)
            with self.path.open("a", encoding="utf-8") as file:
                file.write(json.dumps(asdict(event), ensure_ascii=False) + "\n")
            return event

    def latest(self, event_type: str) -> SessionEvent | None:
        return next((event for event in reversed(self.events()) if event.type == event_type), None)

    def checkpoint(self, messages: list[dict], **state: Any) -> SessionEvent:
        return self.append("checkpoint", {"messages": messages, **state})

    def resume(self) -> dict[str, Any] | None:
        event = self.latest("checkpoint")
        return event.data if event else None

    def compact(self, summary: str, replaced_through_seq: int, **metadata: Any) -> SessionEvent:
        return self.append(
            "compaction", {"summary": summary, "replaced_through_seq": replaced_through_seq, **metadata}
        )
