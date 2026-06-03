"""Structured target inspectors for accessibility and OCR signals."""

from __future__ import annotations

import csv
import shutil
import subprocess
from pathlib import Path

from typing import Any

from screen_agent.models import Bounds, TargetCandidate


def inspect_accessibility(limit: int = 120) -> tuple[list[TargetCandidate], list[str]]:
    """Best-effort macOS Accessibility inspection via System Events.

    This requires Accessibility permission for the terminal/Codex host. If
    permission is missing, V1 degrades to OCR without failing the whole command.
    """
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
                    "tab_url": payload.get("url"),
                    "tab_title": payload.get("title"),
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


def inspect_ocr(
    screenshot_path: Path | None,
    *,
    coordinate_scale: tuple[float, float] = (1.0, 1.0),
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
            bounds = scaled_bounds(
                Bounds(
                    int(float(row.get("left") or 0)),
                    int(float(row.get("top") or 0)),
                    int(float(row.get("width") or 1)),
                    int(float(row.get("height") or 1)),
                ),
                coordinate_scale[0],
                coordinate_scale[1],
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
