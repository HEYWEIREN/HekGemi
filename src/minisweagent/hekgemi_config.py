"""Layered TOML configuration for the HekGemi product runtime."""

import json
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import Any

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib


DEFAULT_CONFIG: dict[str, Any] = {
    "model": {
        "model_class": "openai_response",
        "state_mode": "stateless",
        "format_error_template": (
            "Your previous response was rejected: {{ error }} "
            "Return a valid tool call, or a final assistant message when the task is complete."
        ),
    },
    "agent": {
        "agent_class": "codex",
        "system_template": (
            "You are HekGemi, a precise software engineering agent working inside a bounded workspace. "
            "Inspect evidence before changing code, make only task-relevant changes, and verify the result.\n\n"
            "The HekGemi control plane (mini-web App Server and its UI) may already listen on ports such as "
            "8000 and 5173. Never stop, kill, taskkill, or restart those host processes to free ports. "
            "If this workspace app wants the same ports, start it on different ports (for example "
            "8001/5174) or tell the user to free the ports outside this session. "
            "On Windows, never background long-lived servers with Start-Process -RedirectStandard*, "
            "cmd start /B, or foreground uvicorn/npm run dev inside the agent shell — those hang the tool. "
            "Use Start-Process -WindowStyle Hidden (no redirects) or a project start script, then verify "
            "with HTTP checks.\n\n"
            "{{ agents_instructions }}"
            "\n\nAvailable skills (load full instructions only when needed):\n{{ skills_metadata }}"
        ),
        "instance_template": "Complete this task: {{ task }}",
        "approval_policy": "on-request",
        "cost_limit": 3.0,
        "auto_compact_token_limit": 100_000,
        "compact_keep_tokens": 20_000,
    },
    "environment": {
        "environment_class": "sandbox",
        "network_access": False,
        "env": {"PAGER": "cat", "MANPAGER": "cat"},
    },
}


@dataclass(frozen=True)
class ConfigSnapshot:
    data: dict[str, Any]
    sources: tuple[str, ...]
    project_trusted: bool


def _merge(base: dict[str, Any], update: dict[str, Any]) -> dict[str, Any]:
    result = deepcopy(base)
    for key, value in update.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _merge(result[key], value)
        else:
            result[key] = deepcopy(value)
    return result


def _read(path: Path) -> dict[str, Any]:
    with path.open("rb") as file:
        value = tomllib.load(file)
    if not isinstance(value, dict):
        raise ValueError(f"Configuration root must be a table: {path}")
    return value


def trusted_workspaces(home: Path) -> set[Path]:
    path = home / "trusted-workspaces.json"
    if not path.exists():
        return set()
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError(f"Trusted workspaces must be a JSON string array: {path}")
    return {Path(item).expanduser().resolve() for item in value}


def set_workspace_trust(home: Path, cwd: Path, *, trusted: bool) -> None:
    home.mkdir(parents=True, exist_ok=True)
    workspaces = trusted_workspaces(home)
    resolved = cwd.expanduser().resolve()
    workspaces.add(resolved) if trusted else workspaces.discard(resolved)
    (home / "trusted-workspaces.json").write_text(
        json.dumps(sorted(str(path) for path in workspaces), indent=2) + "\n", encoding="utf-8"
    )


def load_config(
    home: Path,
    cwd: Path,
    *,
    profile: str = "",
    overrides: dict[str, Any] | None = None,
    system_path: Path = Path("/etc/hekgemi/config.toml"),
) -> ConfigSnapshot:
    home = home.expanduser().resolve()
    cwd = cwd.expanduser().resolve()
    data = deepcopy(DEFAULT_CONFIG)
    sources = ["defaults"]
    paths = [system_path, home / "config.toml"]
    if profile:
        if "/" in profile or "\\" in profile or profile in {".", ".."}:
            raise ValueError("Profile must be a simple name")
        paths.append(home / "profiles" / f"{profile}.toml")
    for path in paths:
        if path.is_file():
            data = _merge(data, _read(path))
            sources.append(str(path))

    trusted = cwd in trusted_workspaces(home)
    project_path = cwd / ".hekgemi" / "config.toml"
    if trusted and project_path.is_file():
        project = _read(project_path)
        forbidden = project.keys() & {"provider", "auth", "telemetry"}
        if forbidden:
            raise ValueError(f"Project config cannot override host settings: {', '.join(sorted(forbidden))}")
        if project.get("environment", {}).get("mode") == "danger-full-access":
            raise ValueError("Project config cannot enable danger-full-access")
        data = _merge(data, project)
        sources.append(str(project_path))
    if overrides:
        data = _merge(data, overrides)
        sources.append("cli")
    return ConfigSnapshot(data, tuple(sources), trusted)


def _toml_value(value: Any) -> str:
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        return "[" + ", ".join(_toml_value(item) for item in value) + "]"
    raise ValueError(f"Unsupported TOML value: {type(value).__name__}")


def _dump_toml(data: dict[str, Any], prefix: tuple[str, ...] = ()) -> list[str]:
    lines = [f"{key} = {_toml_value(value)}" for key, value in data.items() if not isinstance(value, dict)]
    for key, value in data.items():
        if not isinstance(value, dict):
            continue
        section = (*prefix, key)
        if lines:
            lines.append("")
        lines.append(f"[{'.'.join(section)}]")
        lines.extend(_dump_toml(value, section))
    return lines


def write_config_values(home: Path, cwd: Path, values: dict[str, Any], *, scope: str = "user") -> Path:
    home = home.expanduser().resolve()
    cwd = cwd.expanduser().resolve()
    if scope == "project":
        if cwd not in trusted_workspaces(home):
            raise PermissionError("Project configuration requires a trusted workspace")
        if values.keys() & {"provider", "auth", "telemetry"}:
            raise ValueError("Project config cannot override host settings")
        if values.get("environment", {}).get("mode") == "danger-full-access":
            raise ValueError("Project config cannot enable danger-full-access")
        path = cwd / ".hekgemi" / "config.toml"
    elif scope == "user":
        path = home / "config.toml"
    else:
        raise ValueError("Config scope must be user or project")
    data = _read(path) if path.is_file() else {}
    data = _merge(data, values)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(_dump_toml(data)).rstrip() + "\n", encoding="utf-8")
    return path
