from __future__ import annotations

from pathlib import Path

import pytest

from minisweagent.workspace_fs import list_workspace, read_workspace, resolve_under_root, resolve_workspace_root


def test_workspace_list_and_read(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "main.py").write_text("print('hi')\n", encoding="utf-8")
    (tmp_path / "README.md").write_text("# hello\n", encoding="utf-8")

    root = resolve_workspace_root(cwd=str(tmp_path))
    listing = list_workspace(root)
    names = {entry["name"] for entry in listing["entries"]}
    assert names == {"README.md", "src"}

    nested = list_workspace(root, "src")
    assert nested["path"] == "src"
    assert nested["entries"][0]["name"] == "main.py"

    preview = read_workspace(root, "src/main.py")
    assert preview["binary"] is False
    assert "print" in preview["content"]


def test_workspace_blocks_escape(tmp_path: Path) -> None:
    root = resolve_workspace_root(cwd=str(tmp_path))
    with pytest.raises(ValueError, match="escapes"):
        resolve_under_root(root, "../outside")


def test_workspace_binary_flag(tmp_path: Path) -> None:
    blob = tmp_path / "blob.bin"
    blob.write_bytes(b"\x00\x01\x02binary")
    root = resolve_workspace_root(cwd=str(tmp_path))
    preview = read_workspace(root, "blob.bin")
    assert preview["binary"] is True
    assert preview["content"] == ""
