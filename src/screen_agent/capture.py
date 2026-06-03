"""Mac-first screenshot and environment capture helpers."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class CaptureResult:
    screenshot_path: Path | None
    active_app: str | None
    screen_size: tuple[int, int] | None
    notes: list[str]


def command_exists(command: str) -> bool:
    return shutil.which(command) is not None


def active_app_name() -> str | None:
    script = 'tell application "System Events" to get name of first process whose frontmost is true'
    try:
        result = subprocess.run(
            ["osascript", "-e", script],
            check=True,
            capture_output=True,
            text=True,
            timeout=3,
        )
    except (subprocess.SubprocessError, FileNotFoundError):
        return None
    return result.stdout.strip() or None


def screen_size() -> tuple[int, int] | None:
    try:
        import pyautogui  # type: ignore

        size = pyautogui.size()
        return int(size.width), int(size.height)
    except Exception:
        return None


def capture_screen(*, keep_artifact: bool = False) -> CaptureResult:
    notes: list[str] = []
    screenshot_path: Path | None = None
    if not command_exists("screencapture"):
        notes.append("screencapture command is unavailable.")
    else:
        suffix = ".png"
        if keep_artifact:
            artifact_dir = Path(".screen-agent/artifacts")
            artifact_dir.mkdir(parents=True, exist_ok=True)
            screenshot_path = artifact_dir / "latest-capture.png"
        else:
            handle = tempfile.NamedTemporaryFile(prefix="screen-agent-", suffix=suffix, delete=False)
            handle.close()
            screenshot_path = Path(handle.name)
        try:
            subprocess.run(["screencapture", "-x", str(screenshot_path)], check=True, timeout=10)
        except subprocess.SubprocessError as exc:
            notes.append(f"screenshot capture failed: {exc}")
            screenshot_path = None

    return CaptureResult(
        screenshot_path=screenshot_path,
        active_app=active_app_name(),
        screen_size=screen_size(),
        notes=notes,
    )


def cleanup_capture(path: Path | None, *, keep_artifact: bool) -> None:
    if path and not keep_artifact:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
