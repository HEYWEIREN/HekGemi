from pathlib import Path

from minisweagent.codex_tools import ToolContext, builtin_tools
from minisweagent.environments.local import LocalEnvironment


def apply_patch(tmp_path: Path, patch: str):
    tool = next(tool for tool in builtin_tools() if tool.name == "apply_patch")
    return tool.execute({"patch": patch}, ToolContext(LocalEnvironment(cwd=str(tmp_path)), tmp_path))


def test_codex_patch_add_update_move_and_delete(tmp_path: Path) -> None:
    (tmp_path / "modify.txt").write_text("one\ntwo\nthree\n", encoding="utf-8")
    (tmp_path / "delete.txt").write_text("remove\n", encoding="utf-8")

    result = apply_patch(
        tmp_path,
        """*** Begin Patch
*** Add File: nested/new.txt
+created
*** Update File: modify.txt
*** Move to: moved.txt
@@
 one
-two
+changed
 three
*** Delete File: delete.txt
*** End Patch""",
    )

    assert result["returncode"] == 0
    assert "A nested/new.txt" in result["output"]
    assert "M moved.txt" in result["output"]
    assert "D delete.txt" in result["output"]
    assert (tmp_path / "nested/new.txt").read_text(encoding="utf-8") == "created\n"
    assert (tmp_path / "moved.txt").read_text(encoding="utf-8") == "one\nchanged\nthree\n"
    assert not (tmp_path / "modify.txt").exists()
    assert not (tmp_path / "delete.txt").exists()


def test_codex_patch_uses_context_headers_and_end_of_file(tmp_path: Path) -> None:
    (tmp_path / "code.py").write_text("def first():\n    pass\n\ndef second():\n    pass\n", encoding="utf-8")

    assert apply_patch(
        tmp_path,
        """*** Begin Patch
*** Update File: code.py
@@ def second():
-    pass
+    return 2
+# eof
*** End of File
*** End Patch""",
    )["returncode"] == 0
    assert (tmp_path / "code.py").read_text(encoding="utf-8").endswith("def second():\n    return 2\n# eof\n")


def test_codex_patch_rejects_unified_diff_and_workspace_escape(tmp_path: Path) -> None:
    assert apply_patch(tmp_path, "--- a/file\n+++ b/file")["returncode"] != 0
    escaped = apply_patch(
        tmp_path,
        """*** Begin Patch
*** Add File: ../outside.txt
+no
*** End Patch""",
    )
    assert escaped["returncode"] != 0
    assert not (tmp_path.parent / "outside.txt").exists()
