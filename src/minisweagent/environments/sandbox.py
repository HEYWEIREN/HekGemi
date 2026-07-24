"""Cross-platform sandbox facade used by the HekGemi runtime."""

import ipaddress
import os
import platform
import re
import shutil
import signal
import subprocess
import threading
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel

from minisweagent.environments.local import LocalEnvironment
from minisweagent.telemetry import span

SandboxMode = Literal["read-only", "workspace-write", "danger-full-access"]


class SandboxEnvironmentConfig(BaseModel):
    cwd: str = ""
    mode: SandboxMode = "workspace-write"
    network_access: bool = False
    network_allowlist: list[str] = []
    allow_private_network: bool = False
    env: dict[str, str] = {}
    timeout: int = 30
    protected_paths: list[str] = [".git", ".hekgemi", ".codex", ".agents/skills"]


class SandboxEnvironment(LocalEnvironment):
    def __init__(self, *, config_class: type = SandboxEnvironmentConfig, **kwargs):
        super().__init__(config_class=config_class, **kwargs)
        self.workspace = Path(self.config.cwd or Path.cwd()).expanduser().resolve()
        self.backend = self._select_backend()
        self.degraded = self.config.mode != "danger-full-access" and self.backend == "local"
        self._process: subprocess.Popen[str] | None = None
        self._lock = threading.Lock()

    def _select_backend(self) -> str:
        if self.config.mode == "danger-full-access":
            return "local"
        if platform.system() == "Linux" and shutil.which("bwrap"):
            return "bubblewrap"
        if platform.system() == "Darwin" and shutil.which("sandbox-exec"):
            return "seatbelt"
        return "local"

    def execute(self, action: dict, cwd: str = "", *, timeout: int | None = None) -> dict[str, Any]:
        command = str(action.get("command", ""))
        resolved_cwd = Path(cwd or self.config.cwd or self.workspace).expanduser().resolve()
        if not resolved_cwd.is_relative_to(self.workspace):
            raise PermissionError("Working directory is outside the sandbox workspace")
        self._guard_network_command(command)
        if self.degraded:
            self._guard_degraded_command(command)
        try:
            with span("hekgemi.sandbox", mode=self.config.mode, backend=self.backend, degraded=self.degraded):
                result = self._run(self._command(command, resolved_cwd), resolved_cwd, timeout or self.config.timeout)
            output: dict[str, Any] = {
                "output": result.stdout,
                "returncode": result.returncode,
                "exception_info": "",
            }
        except Exception as error:
            raw_output = getattr(error, "output", "") or ""
            if isinstance(raw_output, bytes):
                raw_output = raw_output.decode("utf-8", errors="replace")
            output = {
                "output": raw_output,
                "returncode": -1,
                "exception_info": f"An error occurred while executing the command: {error}",
                "extra": {"exception_type": type(error).__name__, "exception": str(error)},
            }
        output.setdefault("extra", {}).update(self.status())
        self._check_finished(output)
        return output

    def _command(self, command: str, cwd: Path) -> list[str]:
        if self.backend == "bubblewrap":
            args = [
                "bwrap",
                "--die-with-parent",
                "--new-session",
                "--ro-bind",
                "/",
                "/",
                "--proc",
                "/proc",
                "--dev",
                "/dev",
                "--tmpfs",
                "/tmp",
            ]
            if not self.config.network_access:
                args.append("--unshare-net")
            bind = "--ro-bind" if self.config.mode == "read-only" else "--bind"
            args.extend([bind, str(self.workspace), str(self.workspace)])
            if self.config.mode == "workspace-write":
                for name in self.config.protected_paths:
                    path = self.workspace / name
                    if path.exists():
                        args.extend(["--ro-bind", str(path), str(path)])
            return [*args, "--chdir", str(cwd), "bash", "-lc", command]
        if self.backend == "seatbelt":
            write_rule = "" if self.config.mode == "read-only" else f'(allow file-write* (subpath "{self.workspace}"))'
            network_rule = "(allow network*)" if self.config.network_access else ""
            profile = f'(version 1)(deny default)(allow process*)(allow file-read*){write_rule}{network_rule}'
            return ["sandbox-exec", "-p", profile, "bash", "-lc", command]
        return ["bash", "-lc", command] if os.name == "posix" else ["powershell", "-NoProfile", "-Command", command]

    def _filtered_env(self) -> dict[str, str]:
        blocked = re.compile(r"(API.?KEY|TOKEN|SECRET|PASSWORD|AUTHORIZATION|CREDENTIAL)", re.IGNORECASE)
        allowed = {
            "PATH",
            "LANG",
            "LANGUAGE",
            "LC_ALL",
            "TERM",
            "TMPDIR",
            "TEMP",
            "TMP",
            "SYSTEMROOT",
            "COMSPEC",
            "PATHEXT",
            "WINDIR",
        }
        return {key: value for key, value in (os.environ | self.config.env).items() if key in allowed or not blocked.search(key)}

    def _guard_degraded_command(self, command: str) -> None:
        lowered = f" {command.lower()} "
        # Allow workspace runtime logs under .agents/logs; still protect other .agents trees.
        scrubbed = re.sub(r"\.agents[/\\]+logs\b", "", lowered)
        if self.config.mode == "workspace-write" and any(
            token in scrubbed for token in (" cd ..", "../", " .git", " .hekgemi", " .codex", " ln -s")
        ):
            raise PermissionError("The degraded sandbox rejected a protected path or traversal")
        if self.config.mode == "workspace-write" and re.search(r"\.agents\b", scrubbed):
            raise PermissionError("The degraded sandbox rejected a protected path or traversal")
        if self.config.mode == "read-only" and any(
            token in lowered
            for token in (" >", " >>", " tee ", " rm ", " mv ", " cp ", " mkdir ", " touch ", " git apply ", " sed -i")
        ):
            raise PermissionError("The degraded read-only sandbox rejected a write-like command")

    def _guard_network_command(self, command: str) -> None:
        lowered = f" {command.lower()} "
        is_network = any(
            token in lowered for token in (" curl ", " wget ", " ssh ", " nc ", " git clone ", " git push ")
        )
        if is_network and not self.config.network_access:
            raise PermissionError("Network access is disabled by the sandbox policy")
        if not is_network:
            return
        hosts = re.findall(r"https?://([^/:\s]+)", command, re.IGNORECASE)
        for host in hosts:
            try:
                address = ipaddress.ip_address(host)
            except ValueError:
                address = None
            if address and (address.is_private or address.is_loopback) and not self.config.allow_private_network:
                raise PermissionError("Private and loopback network targets are blocked")
            if self.config.network_allowlist and not any(
                host == allowed or host.endswith(f".{allowed}") for allowed in self.config.network_allowlist
            ):
                raise PermissionError(f"Network target is not allowlisted: {host}")

    def _run(self, argv: list[str], cwd: Path, timeout: int) -> subprocess.CompletedProcess[str]:
        process = subprocess.Popen(
            argv,
            text=True,
            cwd=cwd,
            env=self._filtered_env(),
            encoding="utf-8",
            errors="replace",
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=os.name == "posix",
        )
        with self._lock:
            self._process = process
        watchdog = threading.Timer(max(timeout, 1) + 2, self.cancel)
        watchdog.daemon = True
        watchdog.start()
        try:
            try:
                stdout, _ = process.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                self.cancel()
                try:
                    stdout, _ = process.communicate(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    stdout, _ = process.communicate()
                raise subprocess.TimeoutExpired(argv, timeout, output=stdout)
            return subprocess.CompletedProcess(argv, process.returncode, stdout=stdout)
        finally:
            watchdog.cancel()
            with self._lock:
                self._process = None

    def cancel(self) -> None:
        with self._lock:
            process = self._process
        if process is None or process.poll() is not None:
            return
        if os.name == "posix":
            os.killpg(process.pid, signal.SIGKILL)
        else:
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True)

    def status(self) -> dict[str, Any]:
        return {
            "sandboxMode": self.config.mode,
            "sandboxBackend": self.backend,
            "sandboxDegraded": self.degraded,
            "networkAccess": self.config.network_access,
        }
