import pytest

from minisweagent.environments.sandbox import SandboxEnvironment


def test_degraded_sandbox_allows_agents_logs(tmp_path) -> None:
    env = SandboxEnvironment(cwd=str(tmp_path), mode="workspace-write")
    command = (
        r"New-Item -ItemType Directory -Force .agents\logs | Out-Null; "
        r"Start-Process python -ArgumentList '-m uvicorn src.app.main:app --port 8001' "
        r"> .agents\logs\backend-8001.out.log 2>&1"
    )
    # Should not raise.
    env._guard_degraded_command(command)


def test_degraded_sandbox_blocks_agents_skills(tmp_path) -> None:
    env = SandboxEnvironment(cwd=str(tmp_path), mode="workspace-write")
    with pytest.raises(PermissionError, match="protected path"):
        env._guard_degraded_command("Remove-Item -Recurse .agents\\skills")


def test_degraded_sandbox_blocks_git_dir(tmp_path) -> None:
    env = SandboxEnvironment(cwd=str(tmp_path), mode="workspace-write")
    with pytest.raises(PermissionError, match="protected path"):
        env._guard_degraded_command("rm -rf .git/hooks")
