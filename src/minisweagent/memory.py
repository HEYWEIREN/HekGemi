"""Opt-in local preference memory; never used as an external fact source."""

import json
from pathlib import Path
from typing import Any


class MemoryStore:
    def __init__(self, home: Path):
        self.path = home / "memory.json"

    def read(self) -> dict[str, Any]:
        return json.loads(self.path.read_text(encoding="utf-8")) if self.path.is_file() else {}

    def write(self, key: str, value: Any, *, consent: bool = False) -> dict[str, Any]:
        if not consent:
            raise PermissionError("Saving memory requires explicit user consent")
        data = self.read()
        data[key] = value
        self.path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return data

    def delete(self, key: str) -> dict[str, Any]:
        data = self.read()
        data.pop(key, None)
        self.path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return data

