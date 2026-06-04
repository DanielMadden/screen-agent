"""Observation orchestration."""

from __future__ import annotations

from screen_agent.capture import capture_screen, cleanup_capture
from screen_agent.inspectors import inspect_accessibility, inspect_ocr
from screen_agent.models import CaptureMode, Observation, now_iso


def ocr_coordinate_transform(
    screenshot_path: object,
    screen_size: tuple[int, int] | None,
    active_window: dict[str, object] | None,
) -> tuple[tuple[float, float], tuple[int, int]]:
    if screenshot_path is None or screen_size is None:
        return (1.0, 1.0), (0, 0)
    try:
        from PIL import Image

        with Image.open(screenshot_path) as image:
            pixel_width, pixel_height = image.size
    except Exception:
        return (1.0, 1.0), (0, 0)
    if pixel_width <= 0 or pixel_height <= 0:
        return (1.0, 1.0), (0, 0)
    bounds = active_window.get("bounds") if active_window else None
    if isinstance(bounds, dict):
        width = int(bounds.get("width") or 0)
        height = int(bounds.get("height") or 0)
        x = int(bounds.get("x") or 0)
        y = int(bounds.get("y") or 0)
        if width > 0 and height > 0:
            return (width / pixel_width, height / pixel_height), (x, y)
    return (screen_size[0] / pixel_width, screen_size[1] / pixel_height), (0, 0)


def observe(
    *,
    keep_artifact: bool = False,
    include_ocr: bool = True,
    capture_mode: CaptureMode = "screen",
    include_accessibility: bool = True,
    window_id: int | None = None,
) -> Observation:
    capture = capture_screen(keep_artifact=keep_artifact, mode=capture_mode, window_id=window_id)
    candidates = []
    notes = []
    if include_accessibility:
        accessibility_candidates, accessibility_notes = inspect_accessibility()
        candidates.extend(accessibility_candidates)
        notes.extend(accessibility_notes)
    if include_ocr:
        coordinate_scale, coordinate_offset = ocr_coordinate_transform(
            capture.screenshot_path,
            capture.screen_size,
            capture.active_window,
        )
        ocr_candidates, ocr_notes = inspect_ocr(
            capture.screenshot_path,
            coordinate_scale=coordinate_scale,
            coordinate_offset=coordinate_offset,
        )
        candidates.extend(ocr_candidates)
        notes.extend(ocr_notes)
    notes.extend(capture.notes)
    screenshot_path = str(capture.screenshot_path) if capture.screenshot_path and keep_artifact else None
    if not keep_artifact:
        cleanup_capture(capture.screenshot_path, keep_artifact=False)
    return Observation(
        timestamp=now_iso(),
        active_app=capture.active_app,
        screen_size=capture.screen_size,
        candidates=candidates,
        screenshot_path=screenshot_path,
        capture_mode=capture.capture_mode,
        active_window=capture.active_window,
        notes=notes,
    )
