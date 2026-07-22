"""Repository instruction discovery."""

from pathlib import Path


def load_agents_instructions(workspace_root: Path, cwd: Path | None = None, global_root: Path | None = None) -> str:
    workspace_root = workspace_root.resolve()
    cwd = (cwd or workspace_root).resolve()
    if not cwd.is_relative_to(workspace_root):
        raise ValueError(f"Working directory is outside workspace: {cwd}")

    files = []
    global_file = (global_root or Path.home() / ".codex") / "AGENTS.md"
    if global_file.is_file():
        files.append(global_file)

    directories = [workspace_root]
    relative = cwd.relative_to(workspace_root)
    for index in range(1, len(relative.parts) + 1):
        directories.append(workspace_root.joinpath(*relative.parts[:index]))
    files.extend(directory / "AGENTS.md" for directory in directories if (directory / "AGENTS.md").is_file())
    return "\n\n".join(f"## Instructions from {file}\n\n{file.read_text(encoding='utf-8')}" for file in files)
