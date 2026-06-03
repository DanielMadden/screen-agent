"""Mac-first screenshot and environment capture helpers."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

from screen_agent.models import Bounds, CaptureMode


@dataclass(frozen=True)
class CaptureResult:
    screenshot_path: Path | None
    active_app: str | None
    screen_size: tuple[int, int] | None
    capture_mode: CaptureMode
    active_window: dict[str, object] | None
    notes: list[str]


@dataclass(frozen=True)
class WindowInfo:
    window_id: int
    owner_name: str
    title: str | None
    bounds: Bounds
    pid: int | None = None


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


def active_window_info() -> tuple[WindowInfo | None, list[str]]:
    notes: list[str] = []
    owner_name = active_app_name()
    if not owner_name:
        return None, ["active app name unavailable; cannot resolve active window."]
    try:
        from Quartz import (  # type: ignore
            CGWindowListCopyWindowInfo,
            kCGNullWindowID,
            kCGWindowListOptionOnScreenOnly,
        )
    except Exception as exc:
        return None, [f"Quartz window APIs unavailable: {exc}"]

    try:
        windows = CGWindowListCopyWindowInfo(kCGWindowListOptionOnScreenOnly, kCGNullWindowID)
    except Exception as exc:
        return None, [f"CGWindowListCopyWindowInfo failed: {exc}"]

    for window in windows or []:
        if window.get("kCGWindowLayer") != 0:
            continue
        if window.get("kCGWindowOwnerName") != owner_name:
            continue
        bounds = window.get("kCGWindowBounds") or {}
        width = int(bounds.get("Width", 0))
        height = int(bounds.get("Height", 0))
        if width <= 1 or height <= 1:
            continue
        return (
            WindowInfo(
                window_id=int(window.get("kCGWindowNumber")),
                owner_name=owner_name,
                title=window.get("kCGWindowName") or None,
                bounds=Bounds(
                    int(bounds.get("X", 0)),
                    int(bounds.get("Y", 0)),
                    width,
                    height,
                ),
                pid=window.get("kCGWindowOwnerPID"),
            ),
            notes,
        )
    return None, [f"no on-screen layer-0 window found for active app {owner_name!r}."]


def capture_screen(*, keep_artifact: bool = False, mode: CaptureMode = "screen") -> CaptureResult:
    notes: list[str] = []
    screenshot_path: Path | None = None
    active_window: WindowInfo | None = None
    capture_args = ["screencapture", "-x"]
    if mode == "active-window":
        active_window, window_notes = active_window_info()
        notes.extend(window_notes)
        if active_window:
            capture_args.extend(["-l", str(active_window.window_id)])
        else:
            notes.append("falling back to full-screen capture because active-window capture is unavailable.")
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
            subprocess.run([*capture_args, str(screenshot_path)], check=True, timeout=10)
        except subprocess.SubprocessError as exc:
            notes.append(f"screenshot capture failed: {exc}")
            screenshot_path = None

    return CaptureResult(
        screenshot_path=screenshot_path,
        active_app=active_app_name(),
        screen_size=screen_size(),
        capture_mode=mode,
        active_window=asdict(active_window) if active_window else None,
        notes=notes,
    )


def cleanup_capture(path: Path | None, *, keep_artifact: bool) -> None:
    if path and not keep_artifact:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
