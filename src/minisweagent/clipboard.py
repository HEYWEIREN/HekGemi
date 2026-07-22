"""Clipboard image capture used by the terminal composer."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path


class PasteImageError(RuntimeError):
    pass


_POWERSHELL_SCRIPT = r"""
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$img = Get-Clipboard -Format Image
if ($null -eq $img) { exit 1 }
$path = Join-Path ([System.IO.Path]::GetTempPath()) ("codex-clipboard-" + [guid]::NewGuid() + ".png")
$img.Save($path, [System.Drawing.Imaging.ImageFormat]::Png)
Write-Output $path
"""


def paste_image_to_temp_png() -> Path:
    if sys.platform == "win32" or _is_wsl():
        return _paste_windows_image()
    if sys.platform == "darwin":
        path = _temp_png_path()
        try:
            if subprocess.run(["pngpaste", str(path)], check=False).returncode == 0:
                return path
        except FileNotFoundError:
            pass
        path.unlink(missing_ok=True)
    else:
        for command in (["wl-paste", "--no-newline", "--type", "image/png"], ["xclip", "-selection", "clipboard", "-t", "image/png", "-o"]):
            try:
                result = subprocess.run(command, check=False, capture_output=True)
            except FileNotFoundError:
                continue
            if result.returncode == 0 and result.stdout.startswith(b"\x89PNG\r\n\x1a\n"):
                path = _temp_png_path()
                path.write_bytes(result.stdout)
                return path
    raise PasteImageError("no image clipboard provider is available")


def _paste_windows_image() -> Path:
    for command in (["powershell.exe"], ["pwsh"], ["powershell"]):
        try:
            result = subprocess.run(
                [*command, "-NoProfile", "-Command", _POWERSHELL_SCRIPT],
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
        except FileNotFoundError:
            continue
        if result.returncode == 0 and (value := result.stdout.strip().lstrip("\ufeff")):
            path = _windows_path_to_wsl(value) if _is_wsl() else Path(value)
            if path.is_file():
                return path
    raise PasteImageError("no image is available on the clipboard")


def _is_wsl() -> bool:
    return "WSL_INTEROP" in os.environ or (
        sys.platform == "linux" and "microsoft" in Path("/proc/sys/kernel/osrelease").read_text().lower()
    )


def _windows_path_to_wsl(value: str) -> Path:
    normalized = value.strip().replace("\\", "/")
    if len(normalized) < 3 or normalized[1:3] != ":/":
        raise PasteImageError(f"PowerShell returned an invalid path: {value}")
    return Path(f"/mnt/{normalized[0].lower()}/{normalized[3:]}")


def _temp_png_path() -> Path:
    descriptor, value = tempfile.mkstemp(prefix="codex-clipboard-", suffix=".png")
    os.close(descriptor)
    return Path(value)
