import os
from pathlib import Path

from minisweagent.codex_tools import ToolContext, builtin_tools
from minisweagent.control_plane import guard_shell_command, register_control_plane
from minisweagent.environments.local import LocalEnvironment
from minisweagent.environments.sandbox import SandboxEnvironment
from minisweagent.shell_hang_guard import guard_windows_shell_hang


def test_list_files_works_without_python3(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("hello", encoding="utf-8")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "b.txt").write_text("x", encoding="utf-8")
    env = SandboxEnvironment(cwd=str(tmp_path), mode="workspace-write")
    context = ToolContext(env, tmp_path)
    tool = next(item for item in builtin_tools() if item.name == "list_files")
    result = tool.execute({"path": ".", "depth": 2}, context)
    assert isinstance(result, dict)
    assert result.get("is_error") is False
    normalized = result["output"].replace("\\", "/")
    assert "a.txt" in normalized
    assert "sub/b.txt" in normalized


def test_shell_blocks_killing_control_plane_pids(tmp_path: Path) -> None:
    register_control_plane(ports={8000}, pids={os.getpid()})
    env = LocalEnvironment(cwd=str(tmp_path))
    context = ToolContext(env, tmp_path)
    tool = next(item for item in builtin_tools() if item.name == "shell")
    result = tool.execute(
        {"command": f"Stop-Process -Id {os.getpid()} -Force"},
        context,
    )
    assert result["is_error"] is True
    assert "protected host process" in result["output"]


def test_guard_blocks_mini_web_named_kill() -> None:
    message = guard_shell_command("taskkill /F /IM mini-web.exe")
    assert message is not None
    assert "control-plane" in message


def test_shell_blocks_start_process_redirect(tmp_path: Path) -> None:
    env = LocalEnvironment(cwd=str(tmp_path))
    context = ToolContext(env, tmp_path)
    tool = next(item for item in builtin_tools() if item.name == "shell")
    result = tool.execute(
        {
            "command": (
                "Start-Process npm.cmd -ArgumentList 'run','dev' "
                "-RedirectStandardOutput out.log -RedirectStandardError err.log -PassThru"
            )
        },
        context,
    )
    assert result["is_error"] is True
    assert "RedirectStandard" in result["output"]


def test_shell_blocks_cmd_start_b_redirect(tmp_path: Path) -> None:
    env = LocalEnvironment(cwd=str(tmp_path))
    context = ToolContext(env, tmp_path)
    tool = next(item for item in builtin_tools() if item.name == "shell")
    result = tool.execute(
        {
            "command": (
                "cmd /c 'start /B python -m uvicorn main:app --host 127.0.0.1 --port 8001 "
                "> uvicorn.log 2>&1'; Start-Sleep -Seconds 5"
            )
        },
        context,
    )
    assert result["is_error"] is True
    assert "start /B" in result["output"]


def test_shell_blocks_foreground_uvicorn(tmp_path: Path) -> None:
    assert guard_windows_shell_hang("python -m uvicorn main:app --port 8001") is not None
    assert guard_windows_shell_hang(
        "Start-Process -FilePath python -ArgumentList '-m','uvicorn','main:app' -WindowStyle Hidden"
    ) is None
