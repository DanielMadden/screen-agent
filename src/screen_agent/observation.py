"""Observation orchestration."""

from __future__ import annotations

from screen_agent.capture import capture_screen, cleanup_capture
from screen_agent.inspectors import inspect_accessibility, inspect_ocr
from screen_agent.models import CaptureMode, Observation, now_iso


def ocr_coordinate_scale(
    screenshot_path: object,
    screen_size: tuple[int, int] | None,
) -> tuple[float, float]:
    if screenshot_path is None or screen_size is None:
        return (1.0, 1.0)
    try:
        from PIL import Image

        with Image.open(screenshot_path) as image:
            pixel_width, pixel_height = image.size
    except Exception:
        return (1.0, 1.0)
    if pixel_width <= 0 or pixel_height <= 0:
        return (1.0, 1.0)
    return (screen_size[0] / pixel_width, screen_size[1] / pixel_height)


def observe(
    *,
    keep_artifact: bool = False,
    include_ocr: bool = True,
    capture_mode: CaptureMode = "screen",
    include_accessibility: bool = True,
) -> Observation:
    capture = capture_screen(keep_artifact=keep_artifact, mode=capture_mode)
    candidates = []
    notes = []
    if include_accessibility:
        accessibility_candidates, accessibility_notes = inspect_accessibility()
        candidates.extend(accessibility_candidates)
        notes.extend(accessibility_notes)
    if include_ocr:
        ocr_candidates, ocr_notes = inspect_ocr(
            capture.screenshot_path,
            coordinate_scale=ocr_coordinate_scale(capture.screenshot_path, capture.screen_size),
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
