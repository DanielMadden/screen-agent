"""Ollama vision adapter for active-window target proposals."""

from __future__ import annotations

import base64
import json
import urllib.error
import urllib.request
from pathlib import Path

from screen_agent.config import Settings
from screen_agent.models import ActionProposal, Bounds, Observation, TargetCandidate
from screen_agent.safety import classify_instruction


def propose_with_ollama_vision(
    instruction: str,
    observation: Observation,
    screenshot_path: Path | None,
    settings: Settings,
) -> tuple[ActionProposal | None, list[str]]:
    notes: list[str] = []
    if screenshot_path is None:
        return None, ["Ollama vision skipped because no screenshot is available."]
    safety = classify_instruction(instruction)
    if not safety.allowed:
        return (
            ActionProposal(
                action_type="click",
                instruction=instruction,
                target=None,
                coordinates=None,
                confidence=0.0,
                reason=safety.reason,
                risk_level="blocked",
                provider="ollama-vision",
                backend="window-vision",
            ),
            [],
        )
    try:
        image_b64 = base64.b64encode(screenshot_path.read_bytes()).decode("ascii")
    except OSError as exc:
        return None, [f"Ollama vision image read failed: {exc}"]

    prompt = (
        "You are proposing one UI click target from a screenshot. "
        "Return only JSON with keys label, x, y, confidence, reason. "
        "Use screen-coordinate pixels from the provided image. "
        f"Instruction: {instruction}"
    )
    payload = {
        "model": "qwen2.5vl:latest",
        "prompt": prompt,
        "images": [image_b64],
        "stream": False,
        "format": "json",
    }
    try:
        request = urllib.request.Request(
            f"{settings.ollama_host}/api/generate",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=60) as response:
            raw = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        return None, [f"Ollama vision request failed: {exc}"]

    try:
        content = json.loads(raw.get("response") or "{}")
        x = int(round(float(content["x"])))
        y = int(round(float(content["y"])))
        confidence = max(0.0, min(1.0, float(content.get("confidence", 0.5))))
        label = str(content.get("label") or "vision target")
        reason = str(content.get("reason") or "Ollama vision target proposal.")
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        return None, [f"Ollama vision response could not be parsed: {exc}"]

    target = TargetCandidate(
        label=label,
        source="vision",
        bounds=Bounds(max(0, x - 8), max(0, y - 8), 16, 16),
        confidence=confidence,
        role="vision-target",
    ).normalized()
    return (
        ActionProposal(
            action_type="click",
            instruction=instruction,
            target=target,
            coordinates=(x, y),
            confidence=confidence,
            reason=reason,
            risk_level="confirm",
            provider="ollama-vision",
            backend="window-vision",
        ),
        notes,
    )
