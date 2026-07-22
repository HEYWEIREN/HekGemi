"""Persistent daemon-owned background terminal sessions."""

import os
import signal
import struct
import subprocess
import threading
from dataclasses import dataclass, field
from pathlib import Path
from uuid import uuid4

from minisweagent.environments.sandbox import SandboxEnvironment


@dataclass
class TerminalSession:
    id: str
    process: subprocess.Popen
    cwd: Path
    master_fd: int | None = None
    output: bytearray = field(default_factory=bytearray)
    reader: threading.Thread | None = None

    def to_dict(self, offset: int = 0) -> dict:
        data = bytes(self.output[offset:]).decode("utf-8", errors="replace")
        return {
            "id": self.id,
            "cwd": str(self.cwd),
            "pid": self.process.pid,
            "running": self.process.poll() is None,
            "returncode": self.process.poll(),
            "output": data,
            "offset": len(self.output),
        }


class TerminalManager:
    def __init__(self):
        self.sessions: dict[str, TerminalSession] = {}

    def exec(
        self,
        command: str,
        cwd: Path,
        *,
        pty: bool = True,
        mode: str = "workspace-write",
        network_access: bool = False,
    ) -> dict:
        cwd = cwd.resolve()
        sandbox = SandboxEnvironment(cwd=str(cwd), mode=mode, network_access=network_access)
        if sandbox.degraded:
            sandbox._guard_degraded_command(command)
        argv = sandbox._command(command, cwd)
        environment = sandbox._filtered_env()
        session_id = uuid4().hex
        if os.name == "posix" and pty:
            import pty as pty_module

            master, slave = pty_module.openpty()
            process = subprocess.Popen(
                argv,
                cwd=cwd,
                env=environment,
                stdin=slave,
                stdout=slave,
                stderr=slave,
                start_new_session=True,
            )
            os.close(slave)
            session = TerminalSession(session_id, process, cwd, master)
        else:
            process = subprocess.Popen(
                argv,
                cwd=cwd,
                env=environment,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
            )
            session = TerminalSession(session_id, process, cwd)
        self.sessions[session_id] = session
        session.reader = threading.Thread(target=self._read, args=(session,), daemon=True)
        session.reader.start()
        return session.to_dict()

    def _read(self, session: TerminalSession) -> None:
        source = session.master_fd if session.master_fd is not None else session.process.stdout
        while True:
            try:
                chunk = os.read(source, 4096) if isinstance(source, int) else source.read(4096)
            except OSError:
                break
            if not chunk:
                break
            session.output.extend(chunk)

    def write(self, session_id: str, data: str) -> dict:
        session = self.sessions[session_id]
        if session.master_fd is not None:
            os.write(session.master_fd, data.encode())
        else:
            assert session.process.stdin is not None
            session.process.stdin.write(data.encode())
            session.process.stdin.flush()
        return session.to_dict()

    def resize(self, session_id: str, rows: int, columns: int) -> dict:
        session = self.sessions[session_id]
        if session.master_fd is not None:
            import fcntl
            import termios

            fcntl.ioctl(session.master_fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, columns, 0, 0))
        return session.to_dict()

    def terminate(self, session_id: str) -> dict:
        session = self.sessions[session_id]
        if session.process.poll() is None:
            os.killpg(session.process.pid, signal.SIGTERM) if os.name == "posix" else session.process.terminate()
        return session.to_dict()

    def read(self, session_id: str, offset: int = 0) -> dict:
        return self.sessions[session_id].to_dict(offset)

    def list(self) -> list[dict]:
        return [session.to_dict(len(session.output)) for session in self.sessions.values()]
