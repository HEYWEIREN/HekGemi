"""Protect the HekGemi control plane (mini-web / UI) from agent self-kill."""

from __future__ import annotations

import os
import re
import subprocess
from typing import Iterable

_CONTROL_PORTS: set[int] = set()
_CONTROL_PIDS: set[int] = set()

_KILL_HINT = re.compile(
    r"Stop-Process|taskkill|\bkill\b|Terminate-Process|Remove-Process",
    re.IGNORECASE,
)
_HOST_MARKER = re.compile(r"mini-web|minisweagent\.run\.web|hekgemi[/\\]frontend", re.IGNORECASE)


def register_control_plane(*, ports: Iterable[int] | None = None, pids: Iterable[int] | None = None) -> None:
    """Record ports/PIDs owned by the HekGemi host process."""
    if ports:
        _CONTROL_PORTS.update(int(port) for port in ports if int(port) > 0)
    if pids:
        _CONTROL_PIDS.update(int(pid) for pid in pids if int(pid) > 0)
    _CONTROL_PIDS.add(os.getpid())


def control_ports() -> set[int]:
    return set(_CONTROL_PORTS)


def protected_pids() -> set[int]:
    pids = set(_CONTROL_PIDS)
    pids.add(os.getpid())
    try:
        pids.add(os.getppid())
    except AttributeError:
        pass
    if _CONTROL_PORTS:
        pids |= _listener_pids(_CONTROL_PORTS)
    return {pid for pid in pids if pid > 0}


def guard_shell_command(command: str) -> str | None:
    """Return an error message when a shell command would kill the control plane."""
    text = command or ""
    if not text.strip():
        return None

    if _KILL_HINT.search(text) and _HOST_MARKER.search(text):
        return (
            "Refusing to stop HekGemi control-plane processes (mini-web / UI). "
            "If the workspace app needs ports 8000/5173, start it on different ports "
            "(for example 8001/5174) instead of killing the host."
        )

    if not _KILL_HINT.search(text):
        return None

    protected = protected_pids()
    targeted = _extract_candidate_pids(text)
    overlap = sorted(targeted & protected)
    if not overlap:
        return None

    ports = ", ".join(str(port) for port in sorted(_CONTROL_PORTS)) or "control ports"
    return (
        f"Refusing to kill protected host process(es): {', '.join(map(str, overlap))}. "
        f"Those PIDs belong to the HekGemi control plane (listening on {ports}). "
        "Start the workspace project on different ports instead."
    )


def _extract_candidate_pids(command: str) -> set[int]:
    return {int(match) for match in re.findall(r"\b(\d{2,7})\b", command)}


def _listener_pids(ports: set[int]) -> set[int]:
    if not ports:
        return set()
    try:
        if os.name == "nt":
            completed = subprocess.run(
                ["netstat", "-ano", "-p", "tcp"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=5,
                check=False,
            )
        else:
            completed = subprocess.run(
                ["ss", "-lptn"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=5,
                check=False,
            )
            if completed.returncode != 0:
                completed = subprocess.run(
                    ["netstat", "-lntp"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=5,
                    check=False,
                )
    except (OSError, subprocess.TimeoutExpired):
        return set()

    found: set[int] = set()
    for line in completed.stdout.splitlines():
        if os.name == "nt" and "LISTENING" not in line.upper():
            continue
        local_match = re.search(r"(\d+\.\d+\.\d+\.\d+|\[::\]|::|\*):(\d+)", line)
        if not local_match:
            local_match = re.search(r":(\d+)\s", line)
            if not local_match:
                continue
            port = int(local_match.group(1))
        else:
            port = int(local_match.group(local_match.lastindex or 2))
        if port not in ports:
            continue
        pid_match = re.search(r"pid=(\d+)", line, re.IGNORECASE) or re.search(r"(\d+)\s*$", line.strip())
        if pid_match:
            found.add(int(pid_match.group(1)))
    return found
