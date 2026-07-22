"""Small persisted scheduler for local HekGemi turns."""

from __future__ import annotations

import json
import subprocess
import threading
import time
from pathlib import Path
from typing import Any
from uuid import uuid4

from minisweagent.runtime import ThreadManager


class AutomationManager:
    def __init__(self, manager: ThreadManager):
        self.manager = manager
        self.path = manager.store.root / "automations.json"
        self.timers: dict[str, threading.Timer] = {}
        for automation in self.list():
            if automation.get("enabled", True):
                self._arm(automation)

    def list(self) -> list[dict[str, Any]]:
        return json.loads(self.path.read_text(encoding="utf-8")) if self.path.is_file() else []

    def _save(self, automations: list[dict[str, Any]]) -> None:
        self.path.write_text(json.dumps(automations, indent=2) + "\n", encoding="utf-8")

    def create(
        self,
        prompt: str,
        cwd: Path,
        *,
        run_at: float | None = None,
        interval_seconds: float = 0,
        permission_profile: str = "workspace-write",
        thread_id: str = "",
    ) -> dict[str, Any]:
        automation = {
            "id": uuid4().hex,
            "prompt": prompt,
            "cwd": str(cwd.resolve()),
            "runAt": run_at or time.time(),
            "intervalSeconds": interval_seconds,
            "permissionProfile": permission_profile,
            "threadId": thread_id,
            "enabled": True,
            "lastStatus": "scheduled",
            "lastError": "",
        }
        automations = self.list()
        automations.append(automation)
        self._save(automations)
        self._arm(automation)
        return automation

    def _arm(self, automation: dict[str, Any]) -> None:
        delay = max(0.0, float(automation["runAt"]) - time.time())
        timer = threading.Timer(delay, self._run, args=(automation["id"],))
        timer.daemon = True
        self.timers[automation["id"]] = timer
        timer.start()

    def _run(self, automation_id: str) -> None:
        automations = self.list()
        automation = next((item for item in automations if item["id"] == automation_id), None)
        if automation is None or not automation.get("enabled", True):
            return
        try:
            thread_id = automation.get("threadId")
            if thread_id:
                if self.manager.store.active_turn(thread_id):
                    raise RuntimeError("Target thread is busy")
            else:
                cwd = Path(automation["cwd"])
                worktree = self.manager.store.root / "worktrees" / f"automation-{automation_id[:8]}"
                branch = f"codex/automation-{automation_id[:8]}"
                try:
                    subprocess.run(
                        ["git", "-C", str(cwd), "worktree", "add", "-b", branch, str(worktree)],
                        check=True,
                        capture_output=True,
                        text=True,
                    )
                    cwd = worktree
                except subprocess.CalledProcessError:
                    pass
                thread = self.manager.create_thread(
                    cwd,
                    name=f"Automation: {automation['prompt'][:50]}",
                    permission_profile=automation["permissionProfile"],
                    git_info={"worktree": cwd == worktree, "branch": branch, "automationId": automation_id},
                )
                thread_id = thread.id
                automation["threadId"] = thread_id
            self.manager.start_turn(thread_id, automation["prompt"], background=True)
            automation["lastStatus"] = "started"
            automation["lastError"] = ""
        except Exception as error:
            automation["lastStatus"] = "failed"
            automation["lastError"] = str(error) or type(error).__name__
        interval = float(automation.get("intervalSeconds", 0))
        if interval:
            automation["runAt"] = time.time() + interval
        else:
            automation["enabled"] = False
        self._save(automations)
        if interval:
            self._arm(automation)

    def delete(self, automation_id: str) -> None:
        if timer := self.timers.pop(automation_id, None):
            timer.cancel()
        automations = self.list()
        if not any(item["id"] == automation_id for item in automations):
            raise KeyError(automation_id)
        self._save([item for item in automations if item["id"] != automation_id])
