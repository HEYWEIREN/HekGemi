"""Refuse Windows shell patterns that hang the agent until a child process exits."""

from __future__ import annotations

import os
import re

_START_PROCESS = re.compile(r"Start-Process", re.IGNORECASE)
_REDIRECT_STANDARD = re.compile(r"-RedirectStandard(Output|Error)", re.IGNORECASE)
_CMD_START = re.compile(r"(?:cmd\s+/c\s+.*\bstart\b|\bstart\s+/B\b)", re.IGNORECASE | re.DOTALL)
_REDIRECT_OPS = re.compile(r"(>>?|2>&1|2>|1>|Out-File|\|)", re.IGNORECASE)
_LONG_SERVER = re.compile(
    r"("
    r"uvicorn\b|"
    r"npm(?:\.cmd)?\s+run\s+dev\b|"
    r"(?:^|[;&|]\s*)vite\b|"
    r"python(?:\s+-m)?\s+http\.server\b|"
    r"npx\s+vite\b"
    r")",
    re.IGNORECASE,
)
_DETACHED = re.compile(r"Start-Process|Start-Job", re.IGNORECASE)
_WAIT_JOB = re.compile(r"Wait-Job(?![^\n]*-Timeout)", re.IGNORECASE)

_ADVICE = (
    "Use Start-Process -WindowStyle Hidden without -RedirectStandardOutput/Error, "
    "or a project script such as .\\scripts\\start-alongside-hekgemi.ps1, "
    "then verify with Invoke-WebRequest / curl."
)


def guard_windows_shell_hang(command: str) -> str | None:
    """Return an error message for Windows commands that commonly deadlock the tool shell."""
    if os.name != "nt":
        return None
    text = command or ""
    if not text.strip():
        return None

    if _START_PROCESS.search(text) and _REDIRECT_STANDARD.search(text):
        return (
            "Refusing Start-Process with -RedirectStandardOutput/Error: it blocks the agent shell "
            f"until the child exits. {_ADVICE}"
        )

    if _CMD_START.search(text):
        return (
            "Refusing cmd.exe `start /B` (especially with redirection): Windows often keeps the "
            f"agent shell attached until the server process exits. {_ADVICE}"
        )

    if _WAIT_JOB.search(text):
        return (
            "Refusing Wait-Job without -Timeout: it can block the agent shell forever. "
            "Use Wait-Job -Timeout <seconds> or poll Receive-Job / HTTP health checks."
        )

    if _LONG_SERVER.search(text) and not _DETACHED.search(text):
        return (
            "Refusing to run a long-lived server in the foreground inside the agent shell "
            f"(uvicorn / vite / npm run dev). {_ADVICE}"
        )

    # Start-Process/Start-Job with shell redirects onto the same invocation still hangs often.
    if _DETACHED.search(text) and _REDIRECT_OPS.search(text) and _REDIRECT_STANDARD.search(text) is None:
        # Allow ordinary pipes in unrelated parts; only warn when redirect likely applies to the server.
        if _LONG_SERVER.search(text) and re.search(r"(>|>>|2>&1|Out-File)", text):
            return (
                "Refusing detached server start combined with stdout/stderr redirection in the same "
                f"shell command (hang risk). {_ADVICE}"
            )

    return None
