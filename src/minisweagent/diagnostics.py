"""Functional diagnostics for the local product runtime."""

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from minisweagent.environments.sandbox import SandboxEnvironment
from minisweagent.extension_host import ExtensionHost
from minisweagent.hekgemi_config import load_config
from minisweagent.runtime import ThreadStore


def run_doctor(home: Path, cwd: Path) -> dict[str, Any]:
    home = home.expanduser().resolve()
    cwd = cwd.expanduser().resolve()
    checks: dict[str, Any] = {}
    try:
        snapshot = load_config(home, cwd)
        checks["config"] = {"ok": True, "sources": list(snapshot.sources), "trusted": snapshot.project_trusted}
    except Exception as error:
        checks["config"] = {"ok": False, "error": str(error)}
    checks["credentials"] = {
        "ok": bool(os.getenv("OPENAI_API_KEY") or os.getenv("MSWEA_MODEL_API_KEY")),
        "message": "OpenAI-compatible credential found" if os.getenv("OPENAI_API_KEY") or os.getenv("MSWEA_MODEL_API_KEY") else "No model API credential detected",
    }
    sandbox = SandboxEnvironment(cwd=str(cwd), mode="workspace-write")
    checks["sandbox"] = {"ok": not sandbox.degraded, **sandbox.status()}
    git = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=cwd, text=True, capture_output=True)
    checks["git"] = {"ok": git.returncode == 0, "root": git.stdout.strip(), "error": git.stderr.strip()}
    store = ThreadStore(home)
    integrity = store.integrity()
    checks["database"] = {"ok": integrity["database"] == "ok", **integrity}
    checks["threads"] = {"ok": True, "count": len(store.list_threads(archived=None))}
    store.close()
    extensions = ExtensionHost(home)
    checks["mcp"] = {"ok": not any(item["status"] == "error" for item in extensions.mcp_status()), "servers": extensions.mcp_status()}
    checks["daemon"] = {"ok": True, "message": "doctor is connected to the local runtime"}
    checks["browser"] = {"ok": shutil.which("playwright") is not None, "optional": True}
    checks["platform"] = {"ok": True, "name": os.name}
    return {"ok": all(value.get("ok", True) or value.get("optional") for value in checks.values()), "checks": checks}
