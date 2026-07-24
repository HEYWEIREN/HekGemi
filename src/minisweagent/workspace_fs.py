"""Sandboxed workspace filesystem helpers for App Server RPC."""

from __future__ import annotations

import difflib
import os
import time
from pathlib import Path
from typing import Any

MAX_PREVIEW_BYTES = 512_000
MAX_WRITE_BYTES = 2_000_000
TEXT_SAMPLE = 4096
MAX_IMPORT_BYTES = 5_000_000
MAX_SNAPSHOT_FILES = 4_000
MAX_SNAPSHOT_CONTENT_BYTES = 200_000
MAX_SNAPSHOT_TOTAL_CONTENT = 4_000_000
SKIP_DIR_NAMES = {
    ".git",
    ".hg",
    ".svn",
    ".hekgemi",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    ".tox",
    "dist",
    "build",
    ".next",
    ".turbo",
    "coverage",
    ".idea",
    ".vscode",
}


def repair_path_encoding(raw: str) -> str:
    """Recover paths whose UTF-8 bytes were mis-decoded as Latin-1/CP1252."""
    text = (raw or "").strip()
    if not text:
        return text
    candidate = Path(text).expanduser()
    if candidate.exists():
        return text
    for encoding in ("latin-1", "cp1252"):
        try:
            repaired = text.encode(encoding).decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            continue
        if Path(repaired).expanduser().exists():
            return repaired
    return text


def pick_directory(initial: str = "") -> str:
    """Open a native directory chooser (local desktop App Server)."""
    try:
        import tkinter as tk
        from tkinter import filedialog
    except Exception as error:  # pragma: no cover - depends on GUI libs
        raise ValueError(f"Directory picker unavailable: {error}") from error

    root = tk.Tk()
    root.withdraw()
    try:
        root.attributes("-topmost", True)
    except tk.TclError:
        pass
    try:
        chosen = filedialog.askdirectory(
            initialdir=repair_path_encoding(initial) or None,
            mustexist=True,
            title="选择工作目录",
        )
    finally:
        root.destroy()
    return repair_path_encoding(str(Path(chosen).resolve())) if chosen else ""


def pick_files(*, initial: str = "", multiple: bool = True) -> list[str]:
    """Open a native multi-file chooser and return absolute paths."""
    try:
        import tkinter as tk
        from tkinter import filedialog
    except Exception as error:  # pragma: no cover
        raise ValueError(f"File picker unavailable: {error}") from error

    root = tk.Tk()
    root.withdraw()
    try:
        root.attributes("-topmost", True)
    except tk.TclError:
        pass
    try:
        selected = filedialog.askopenfilenames(
            initialdir=initial or None,
            title="选择要导入的文件",
        )
    finally:
        root.destroy()
    if not selected:
        return []
    paths = [str(Path(item).expanduser().resolve()) for item in selected]
    return paths if multiple else paths[:1]


def import_files_into_workspace(
    root: Path,
    files: list[dict[str, Any]],
    *,
    dest: str = "",
) -> dict[str, Any]:
    """Write browser-picked file payloads under the workspace root."""
    import base64

    target_dir = resolve_under_root(root, dest or ".")
    if not target_dir.exists():
        target_dir.mkdir(parents=True, exist_ok=True)
    if not target_dir.is_dir():
        raise ValueError(f"Import destination is not a directory: {target_dir}")

    written: list[dict[str, Any]] = []
    for index, item in enumerate(files):
        if not isinstance(item, dict):
            raise ValueError(f"Import file at index {index} must be an object")
        name = str(item.get("name") or "").strip()
        if not name or "/" in name or "\\" in name or name in {".", ".."}:
            raise ValueError(f"Invalid import file name at index {index}")
        payload = str(item.get("contentBase64") or "")
        try:
            data = base64.b64decode(payload, validate=False)
        except Exception as error:
            raise ValueError(f"Invalid base64 for {name}") from error
        if len(data) > MAX_IMPORT_BYTES:
            raise ValueError(f"{name} exceeds {MAX_IMPORT_BYTES} byte import limit")
        out = resolve_under_root(root, str((target_dir / name).relative_to(root)))
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)
        written.append(
            {
                "name": name,
                "path": str(out.relative_to(root)).replace("\\", "/"),
                "size": len(data),
            }
        )
    return {"root": str(root), "written": written}


def resolve_workspace_root(*, thread_cwd: str | None = None, cwd: str | None = None) -> Path:
    raw = repair_path_encoding((thread_cwd or cwd or str(Path.cwd())).strip() or str(Path.cwd()))
    root = Path(raw).expanduser().resolve()
    if not root.exists() or not root.is_dir():
        raise ValueError(f"Workspace root does not exist: {root}")
    return root


def resolve_under_root(root: Path, relative: str | None = None) -> Path:
    candidate = root if not relative or relative in {".", "./"} else (root / relative)
    resolved = candidate.expanduser().resolve()
    try:
        resolved.relative_to(root)
    except ValueError as error:
        raise ValueError("Path escapes workspace root") from error
    if resolved.is_symlink():
        link_target = resolved.resolve()
        try:
            link_target.relative_to(root)
        except ValueError as error:
            raise ValueError("Symlink escapes workspace root") from error
    return resolved


def list_workspace(root: Path, relative: str | None = None) -> dict[str, Any]:
    target = resolve_under_root(root, relative)
    if not target.exists():
        raise ValueError(f"Path not found: {target}")
    if not target.is_dir():
        raise ValueError(f"Not a directory: {target}")
    entries: list[dict[str, Any]] = []
    for child in sorted(target.iterdir(), key=lambda item: (not item.is_dir(), item.name.lower())):
        try:
            child_resolved = resolve_under_root(root, str(child.relative_to(root)))
        except ValueError:
            continue
        try:
            stat = child_resolved.stat()
        except OSError:
            continue
        entry_type = "dir" if child_resolved.is_dir() else "file"
        entries.append(
            {
                "name": child_resolved.name,
                "path": str(child_resolved.relative_to(root)).replace("\\", "/"),
                "type": entry_type,
                "size": 0 if entry_type == "dir" else int(stat.st_size),
                "mtime": float(stat.st_mtime),
            }
        )
    rel = "" if target == root else str(target.relative_to(root)).replace("\\", "/")
    return {"root": str(root), "path": rel, "entries": entries}


def _looks_binary(sample: bytes) -> bool:
    if b"\x00" in sample:
        return True
    try:
        sample.decode("utf-8")
    except UnicodeDecodeError:
        return True
    return False


def read_workspace(
    root: Path,
    relative: str,
    *,
    offset: int = 0,
    limit: int = MAX_PREVIEW_BYTES,
) -> dict[str, Any]:
    target = resolve_under_root(root, relative)
    if not target.exists():
        raise ValueError(f"Path not found: {target}")
    if not target.is_file():
        raise ValueError(f"Not a file: {target}")
    stat = target.stat()
    size = int(stat.st_size)
    with target.open("rb") as handle:
        sample = handle.read(TEXT_SAMPLE)
        binary = _looks_binary(sample)
        if binary:
            return {
                "path": str(target.relative_to(root)).replace("\\", "/"),
                "binary": True,
                "truncated": False,
                "content": "",
                "size": size,
                "mtime": float(stat.st_mtime),
            }
        start = max(0, int(offset))
        max_bytes = max(1, min(int(limit or MAX_PREVIEW_BYTES), MAX_PREVIEW_BYTES))
        handle.seek(start)
        data = handle.read(max_bytes + 1)
    truncated = len(data) > max_bytes or start + len(data) < size
    text = data[:max_bytes].decode("utf-8", errors="replace")
    return {
        "path": str(target.relative_to(root)).replace("\\", "/"),
        "binary": False,
        "truncated": truncated,
        "content": text,
        "size": size,
        "mtime": float(stat.st_mtime),
    }


def write_workspace(
    root: Path,
    relative: str,
    content: str,
    *,
    expected_mtime: float | None = None,
    create_parents: bool = True,
) -> dict[str, Any]:
    """Write a UTF-8 text file under the workspace root."""
    if not isinstance(content, str):
        raise ValueError("content must be a string")
    data = content.encode("utf-8")
    if len(data) > MAX_WRITE_BYTES:
        raise ValueError(f"Content exceeds {MAX_WRITE_BYTES} byte write limit")

    # Allow creating new files: resolve parent, then join the leaf name.
    rel = (relative or "").replace("\\", "/").strip().lstrip("/")
    if not rel or rel in {".", ".."} or ".." in Path(rel).parts:
        raise ValueError(f"Invalid path: {relative}")
    target = resolve_under_root(root, rel)
    if target.exists() and target.is_dir():
        raise ValueError(f"Path is a directory: {target}")
    if expected_mtime is not None and target.exists():
        current = float(target.stat().st_mtime)
        if abs(current - float(expected_mtime)) > 0.001:
            raise ValueError("File changed on disk; reload before saving")
    if create_parents:
        target.parent.mkdir(parents=True, exist_ok=True)
    elif not target.parent.exists():
        raise ValueError(f"Parent directory missing: {target.parent}")

    with target.open("wb") as handle:
        handle.write(data)
    stat = target.stat()
    return {
        "path": str(target.relative_to(root)).replace("\\", "/"),
        "size": int(stat.st_size),
        "mtime": float(stat.st_mtime),
    }


def import_local_paths(
    root: Path,
    paths: list[str],
    *,
    dest: str = "",
) -> dict[str, Any]:
    """Copy absolute local files chosen via native dialog into the workspace."""
    target_dir = resolve_under_root(root, dest or ".")
    if not target_dir.exists():
        target_dir.mkdir(parents=True, exist_ok=True)
    if not target_dir.is_dir():
        raise ValueError(f"Import destination is not a directory: {target_dir}")

    written: list[dict[str, Any]] = []
    for raw in paths:
        src = Path(raw).expanduser().resolve()
        if not src.is_file():
            raise ValueError(f"Not a file: {src}")
        size = src.stat().st_size
        if size > MAX_IMPORT_BYTES:
            raise ValueError(f"{src.name} exceeds {MAX_IMPORT_BYTES} byte import limit")
        out = resolve_under_root(root, str((target_dir / src.name).relative_to(root)))
        out.write_bytes(src.read_bytes())
        written.append(
            {
                "name": src.name,
                "path": str(out.relative_to(root)).replace("\\", "/"),
                "size": int(size),
                "source": str(src),
            }
        )
    return {"root": str(root), "written": written}


def _should_skip_dir(name: str) -> bool:
    return name in SKIP_DIR_NAMES or (name.startswith(".") and name not in {".agents"})


def iter_workspace_files(root: Path) -> list[Path]:
    files: list[Path] = []
    root = root.resolve()
    for current, dirnames, filenames in os.walk(root):
        dirnames[:] = [name for name in dirnames if not _should_skip_dir(name)]
        for name in filenames:
            path = Path(current) / name
            files.append(path)
            if len(files) >= MAX_SNAPSHOT_FILES:
                return files
    return files


def snapshot_workspace(root: Path) -> dict[str, Any]:
    """Capture a lightweight workspace baseline for non-git change detection."""
    root = root.resolve()
    files: dict[str, Any] = {}
    total_content = 0
    for path in iter_workspace_files(root):
        try:
            stat = path.stat()
        except OSError:
            continue
        rel = str(path.relative_to(root)).replace("\\", "/")
        entry: dict[str, Any] = {"size": int(stat.st_size), "mtime": float(stat.st_mtime)}
        if (
            stat.st_size <= MAX_SNAPSHOT_CONTENT_BYTES
            and total_content + stat.st_size <= MAX_SNAPSHOT_TOTAL_CONTENT
        ):
            try:
                raw = path.read_bytes()
            except OSError:
                raw = b""
            if not _looks_binary(raw[:TEXT_SAMPLE]):
                entry["content"] = raw.decode("utf-8", errors="replace")
                total_content += len(raw)
        files[rel] = entry
    return {"root": str(root), "capturedAt": time.time(), "files": files}


def _unified_from_texts(path: str, before: str, after: str) -> str:
    before_lines = before.splitlines(keepends=True)
    after_lines = after.splitlines(keepends=True)
    if not before and not after:
        return ""
    return "".join(
        difflib.unified_diff(
            before_lines,
            after_lines,
            fromfile=f"a/{path}" if before else "/dev/null",
            tofile=f"b/{path}",
            n=3,
        )
    )


def filesystem_diff(
    root: Path,
    baseline: dict[str, Any] | None,
    *,
    max_bytes: int = 2_000_000,
    since_mtime: float | None = None,
) -> dict[str, Any]:
    """Diff workspace against a turn baseline (or mtime floor when baseline missing)."""
    root = root.resolve()
    baseline_files = dict((baseline or {}).get("files") or {})
    current: dict[str, dict[str, Any]] = {}
    for path in iter_workspace_files(root):
        try:
            stat = path.stat()
        except OSError:
            continue
        rel = str(path.relative_to(root)).replace("\\", "/")
        try:
            raw = path.read_bytes()
        except OSError:
            continue
        binary = _looks_binary(raw[:TEXT_SAMPLE])
        entry: dict[str, Any] = {
            "size": int(stat.st_size),
            "mtime": float(stat.st_mtime),
            "binary": binary,
        }
        if not binary and stat.st_size <= MAX_SNAPSHOT_CONTENT_BYTES:
            entry["content"] = raw.decode("utf-8", errors="replace")
        current[rel] = entry

    files: list[dict[str, str]] = []
    patch_parts: list[str] = []
    truncated = False

    def append_patch(chunk: str) -> None:
        nonlocal truncated
        if not chunk:
            return
        used = sum(len(part) for part in patch_parts)
        remaining = max_bytes - used
        if remaining <= 0:
            truncated = True
            return
        if len(chunk) > remaining:
            patch_parts.append(chunk[:remaining])
            truncated = True
        else:
            patch_parts.append(chunk)

    # No baseline: approximate with files touched since since_mtime.
    if not baseline_files and since_mtime is not None:
        for rel, after in sorted(current.items()):
            if float(after.get("mtime") or 0) + 0.001 < since_mtime:
                continue
            files.append({"status": "M", "path": rel})
            if after.get("binary"):
                append_patch(f"Binary file b/{rel} changed\n")
            else:
                append_patch(_unified_from_texts(rel, "", str(after.get("content") or "")))
        return {
            "available": True,
            "patch": "".join(patch_parts)[:max_bytes],
            "files": files,
            "dirty": bool(files),
            "truncated": truncated,
            "source": "filesystem",
        }

    if not baseline_files:
        # First observation: establish clean state by returning empty and letting caller store snapshot.
        return {
            "available": True,
            "patch": "",
            "files": [],
            "dirty": False,
            "truncated": False,
            "source": "filesystem",
        }

    for rel in sorted(set(baseline_files) | set(current)):
        before = baseline_files.get(rel)
        after = current.get(rel)
        if before and not after:
            files.append({"status": "D", "path": rel})
            append_patch(_unified_from_texts(rel, str(before.get("content") or ""), ""))
            continue
        if after and not before:
            files.append({"status": "??", "path": rel})
            if after.get("binary"):
                append_patch(f"Binary file b/{rel} is untracked\n")
            else:
                append_patch(_unified_from_texts(rel, "", str(after.get("content") or "")))
            continue
        if not before or not after:
            continue
        changed = int(before.get("size") or -1) != int(after.get("size") or -2) or abs(
            float(before.get("mtime") or 0) - float(after.get("mtime") or 0)
        ) > 0.001
        if not changed and before.get("content") is not None and after.get("content") is not None:
            changed = before.get("content") != after.get("content")
        if not changed:
            continue
        files.append({"status": "M", "path": rel})
        if after.get("binary") or (before.get("content") is None and after.get("content") is None):
            append_patch(f"diff --git a/{rel} b/{rel}\n--- a/{rel}\n+++ b/{rel}\n@@ File modified @@\n")
        else:
            append_patch(
                _unified_from_texts(
                    rel,
                    str(before.get("content") or ""),
                    str(after.get("content") or ""),
                )
            )

    return {
        "available": True,
        "patch": "".join(patch_parts)[:max_bytes],
        "files": files,
        "dirty": bool(files),
        "truncated": truncated,
        "source": "filesystem",
    }
