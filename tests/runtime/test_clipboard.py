from pathlib import Path

import pytest

from minisweagent.clipboard import PasteImageError, _windows_path_to_wsl


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (r"C:\Users\me\AppData\Local\Temp\codex image.png", Path("/mnt/c/Users/me/AppData/Local/Temp/codex image.png")),
        ("D:/tmp/image.png\r\n", Path("/mnt/d/tmp/image.png")),
    ],
)
def test_windows_clipboard_paths_map_to_wsl(value: str, expected: Path) -> None:
    assert _windows_path_to_wsl(value) == expected


def test_windows_clipboard_path_rejects_non_drive_path() -> None:
    with pytest.raises(PasteImageError, match="invalid path"):
        _windows_path_to_wsl("relative/image.png")
