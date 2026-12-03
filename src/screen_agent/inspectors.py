"""Structured target inspectors for accessibility and OCR signals."""

from __future__ import annotations

import csv
import shutil
import subprocess
from pathlib import Path

from typing import Any

from screen_agent.capture import active_window_info
from screen_agent.models import Bounds, TargetCandidate


def inspect_accessibility(limit: int = 120) -> tuple[list[TargetCandidate], list[str]]:
    """Best-effort macOS Accessibility inspection via System Events.

    This requires Accessibility permission for the terminal/Codex host. If
    permission is missing, V1 degrades to OCR without failing the whole command.
    """
    native_candidates, native_notes = inspect_accessibility_native(limit=limit)
    if native_candidates or not any("unavailable" in note for note in native_notes):
        return native_candidates, native_notes
    script = f"""
set outputLines to {{}}
set maxItems to {limit}

tell application "System Events"
  set frontProc to first process whose frontmost is true
  repeat with w in windows of frontProc
    repeat with e in entire contents of w
      if (count of outputLines) is greater than or equal to maxItems then exit repeat
      try
        set nm to ""
        try
          set nm to name of e as text
        end try
        if nm is "" then
          try
            set nm to value of e as text
          end try
        end if
        set roleName to ""
        try
          set roleName to role of e as text
        end try
        if nm is not "" then
          set pos to position of e
          set sz to size of e
          set end of outputLines to nm & tab & roleName & tab & (item 1 of pos as text) & tab & (item 2 of pos as text) & tab & (item 1 of sz as text) & tab & (item 2 of sz as text)
        end if
      end try
    end repeat
  end repeat
end tell
return outputLines
"""
    try:
        result = subprocess.run(
            ["osascript", "-e", script],
            check=True,
            capture_output=True,
            text=True,
            timeout=2,
        )
    except (subprocess.SubprocessError, FileNotFoundError) as exc:
        return [], [f"accessibility inspection unavailable or not permitted: {exc}"]

    candidates: list[TargetCandidate] = []
    for line in result.stdout.splitlines()[:limit]:
        parts = line.split("\t")
        if len(parts) != 6:
            continue
        label, role, x, y, width, height = parts
        try:
            bounds = Bounds(int(float(x)), int(float(y)), int(float(width)), int(float(height)))
        except ValueError:
            continue
        candidates.append(
            TargetCandidate(
                label=label,
                source="accessibility",
                bounds=bounds,
                confidence=0.9,
                role=role,
            ).normalized()
        )
    return candidates, []


def _copy_ax_attribute(ax: Any, attribute: str) -> Any | None:
    try:
        import ApplicationServices as AS  # type: ignore

        error, value = AS.AXUIElementCopyAttributeValue(ax, attribute, None)
    except Exception:
        return None
    if error != 0:
        return None
    return value


def _ax_point(value: Any) -> tuple[int, int] | None:
    try:
        import ApplicationServices as AS  # type: ignore

        ok, point = AS.AXValueGetValue(value, AS.kAXValueCGPointType, None)
    except Exception:
        return None
    if not ok:
        return None
    return int(round(point.x)), int(round(point.y))


def _ax_size(value: Any) -> tuple[int, int] | None:
    try:
        import ApplicationServices as AS  # type: ignore

        ok, size = AS.AXValueGetValue(value, AS.kAXValueCGSizeType, None)
    except Exception:
        return None
    if not ok:
        return None
    return int(round(size.width)), int(round(size.height))


def _bounds_close(bounds: Bounds, position: tuple[int, int], size: tuple[int, int]) -> bool:
    return (
        abs(bounds.x - position[0]) <= 32
        and abs(bounds.y - position[1]) <= 32
        and abs(bounds.width - size[0]) <= 64
        and abs(bounds.height - size[1]) <= 64
    )


def _active_ax_windows(windows: Any, active_title: str | None, active_bounds: Bounds) -> list[Any]:
    try:
        window_list = list(windows)
    except TypeError:
        return []
    selected: list[Any] = []
    for window in window_list:
        title = str(_copy_ax_attribute(window, "AXTitle") or "")
        position = _ax_point(_copy_ax_attribute(window, "AXPosition"))
        size = _ax_size(_copy_ax_attribute(window, "AXSize"))
        title_matches = bool(active_title and active_title in title)
        bounds_match = bool(position and size and _bounds_close(active_bounds, position, size))
        if title_matches or bounds_match:
            selected.append(window)
    return selected or window_list[:1]


def inspect_accessibility_native(limit: int = 120) -> tuple[list[TargetCandidate], list[str]]:
    """Bounded macOS Accessibility inspection via AXUIElement APIs."""
    try:
        import ApplicationServices as AS  # type: ignore
    except Exception as exc:
        return [], [f"native accessibility unavailable: {exc}"]
    try:
        if not AS.AXIsProcessTrusted():
            return [], ["accessibility permission is not trusted for this process."]
    except Exception as exc:
        return [], [f"accessibility trust check failed: {exc}"]

    active_window, window_notes = active_window_info()
    if not active_window or not active_window.pid:
        return [], window_notes or ["active window unavailable for accessibility inspection."]

    app = AS.AXUIElementCreateApplication(active_window.pid)
    windows = _copy_ax_attribute(app, AS.kAXWindowsAttribute) or []
    if not windows:
        return [], [f"no accessibility windows found for {active_window.owner_name}."]
    selected_windows = _active_ax_windows(windows, active_window.title, active_window.bounds)

    max_nodes = max(limit * 12, 200)
    candidates: list[TargetCandidate] = []
    queue: list[tuple[Any, int]] = [(window, 0) for window in selected_windows[:3]]
    visited = 0
    notes = list(window_notes)

    while queue and len(candidates) < limit and visited < max_nodes:
        element, depth = queue.pop(0)
        visited += 1

        role = str(_copy_ax_attribute(element, AS.kAXRoleAttribute) or "")
        label = (
            _copy_ax_attribute(element, AS.kAXTitleAttribute)
            or _copy_ax_attribute(element, AS.kAXDescriptionAttribute)
            or _copy_ax_attribute(element, AS.kAXValueAttribute)
            or ""
        )
        label = str(label).strip()
        position = _ax_point(_copy_ax_attribute(element, AS.kAXPositionAttribute))
        size = _ax_size(_copy_ax_attribute(element, AS.kAXSizeAttribute))
        if label and position and size and size[0] > 0 and size[1] > 0:
            candidates.append(
                TargetCandidate(
                    label=label,
                    source="accessibility",
                    bounds=Bounds(position[0], position[1], size[0], size[1]),
                    confidence=0.9,
                    role=role or "accessibility",
                    metadata={
                        "backend": "accessibility",
                        "active_app": active_window.owner_name,
                        "window_id": active_window.window_id,
                    },
                ).normalized()
            )

        if depth >= 8:
            continue
        children = _copy_ax_attribute(element, AS.kAXChildrenAttribute) or []
        try:
            queue.extend((child, depth + 1) for child in list(children)[:80])
        except TypeError:
            continue

    if visited >= max_nodes and len(candidates) < limit:
        notes.append(f"accessibility walk stopped after {visited} nodes.")
    return candidates, notes


def normalize_dom_candidates(payload: dict[str, Any], limit: int = 400) -> list[TargetCandidate]:
    candidates: list[TargetCandidate] = []
    for item in payload.get("candidates", [])[:limit]:
        label = str(item.get("label") or "").strip()
        rect = item.get("bounds") or {}
        selector = item.get("selector")
        if not label or not selector:
            continue
        try:
            bounds = Bounds(
                int(round(float(rect.get("x", 0)))),
                int(round(float(rect.get("y", 0)))),
                int(round(float(rect.get("width", 1)))),
                int(round(float(rect.get("height", 1)))),
            )
        except (TypeError, ValueError):
            continue
        candidates.append(
            TargetCandidate(
                label=label,
                source="dom",
                bounds=bounds,
                confidence=0.95,
                role=str(item.get("role") or item.get("tag") or "dom"),
                metadata={
                    "backend": "dom",
                    "selector": selector,
                    "id": item.get("id"),
                    "test_id": item.get("testId"),
                    "locator_candidates": item.get("locatorCandidates") or [],
                    "tab_url": payload.get("url"),
                    "tab_title": payload.get("title"),
                    "input_type": item.get("inputType"),
                },
            ).normalized()
        )
    return candidates


def scaled_bounds(bounds: Bounds, scale_x: float, scale_y: float) -> Bounds:
    return Bounds(
        x=round(bounds.x * scale_x),
        y=round(bounds.y * scale_y),
        width=max(1, round(bounds.width * scale_x)),
        height=max(1, round(bounds.height * scale_y)),
    )


def transform_bounds(bounds: Bounds, scale_x: float, scale_y: float, offset_x: int, offset_y: int) -> Bounds:
    return Bounds(
        x=offset_x + round(bounds.x * scale_x),
        y=offset_y + round(bounds.y * scale_y),
        width=max(1, round(bounds.width * scale_x)),
        height=max(1, round(bounds.height * scale_y)),
    )


def inspect_ocr(
    screenshot_path: Path | None,
    *,
    coordinate_scale: tuple[float, float] = (1.0, 1.0),
    coordinate_offset: tuple[int, int] = (0, 0),
    limit: int = 200,
) -> tuple[list[TargetCandidate], list[str]]:
    if screenshot_path is None:
        return [], ["OCR skipped because no screenshot is available."]
    if shutil.which("tesseract") is None:
        return [], ["OCR skipped because tesseract is not installed."]

    try:
        result = subprocess.run(
            ["tesseract", str(screenshot_path), "stdout", "tsv"],
            check=True,
            capture_output=True,
            text=True,
            timeout=20,
        )
    except subprocess.SubprocessError as exc:
        return [], [f"OCR failed: {exc}"]

    candidates: list[TargetCandidate] = []
    reader = csv.DictReader(result.stdout.splitlines(), delimiter="\t")
    for row in reader:
        text = (row.get("text") or "").strip()
        if not text:
            continue
        try:
            confidence = float(row.get("conf") or -1)
            if confidence < 0:
                continue
            bounds = transform_bounds(
                Bounds(
                    int(float(row.get("left") or 0)),
                    int(float(row.get("top") or 0)),
                    int(float(row.get("width") or 1)),
                    int(float(row.get("height") or 1)),
                ),
                coordinate_scale[0],
                coordinate_scale[1],
                coordinate_offset[0],
                coordinate_offset[1],
            )
        except ValueError:
            continue
        candidates.append(
            TargetCandidate(
                label=text,
                source="ocr",
                bounds=bounds,
                confidence=max(0.0, min(1.0, confidence / 100.0)),
                role="text",
            ).normalized()
        )
        if len(candidates) >= limit:
            break
    return candidates, []
