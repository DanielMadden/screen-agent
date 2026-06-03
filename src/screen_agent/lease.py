"""Cursor-control lease and user-takeover helpers."""

from __future__ import annotations

import json
import math
import subprocess
import time
import uuid
from dataclasses import asdict
from pathlib import Path

from screen_agent.models import ActionProposal, BackendName, ControlLease, Observation, PausedFlowState, now_iso


def pointer_position() -> tuple[int, int] | None:
    try:
        import pyautogui  # type: ignore

        pos = pyautogui.position()
        return int(pos.x), int(pos.y)
    except Exception:
        return None


def distance(a: tuple[int, int], b: tuple[int, int]) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def user_took_over(
    start: tuple[int, int] | None,
    end: tuple[int, int] | None,
    *,
    expected_end: tuple[int, int] | None = None,
    threshold_pixels: int = 24,
) -> bool:
    if start is None or end is None:
        return False
    if expected_end is not None and distance(end, expected_end) <= threshold_pixels:
        return False
    return distance(start, end) > threshold_pixels


def request_cursor_lease(proposal: ActionProposal) -> bool:
    target = proposal.target.label if proposal.target else "unknown target"
    message = (
        "screen-agent wants temporary physical cursor control for one action.\n\n"
        f"Instruction: {proposal.instruction}\n"
        f"Target: {target}\n"
        f"Coordinates: {proposal.coordinates}\n\n"
        "Do not use the mouse or keyboard until control is returned."
    )
    script = (
        'display dialog '
        + json.dumps(message)
        + ' buttons {"Cancel", "Grant control"} default button "Grant control" cancel button "Cancel" '
        + 'with title "screen-agent cursor lease"'
    )
    try:
        result = subprocess.run(
            ["osascript", "-e", script],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (subprocess.SubprocessError, FileNotFoundError):
        return False
    return result.returncode == 0 and "Grant control" in result.stdout


def notify_control_returned(message: str = "Mouse control has been returned.") -> None:
    script = f'display notification {json.dumps(message)} with title "screen-agent"'
    try:
        subprocess.run(["osascript", "-e", script], check=False, timeout=3)
    except (subprocess.SubprocessError, FileNotFoundError):
        pass


def create_lease(proposal: ActionProposal, observation: Observation, backend: BackendName) -> ControlLease:
    return ControlLease(
        lease_id=str(uuid.uuid4()),
        backend=backend,
        instruction=proposal.instruction,
        requested_action=proposal,
        started_at=now_iso(),
        active_app=observation.active_app,
        active_window=observation.active_window,
    )


def paused_state(
    instruction: str,
    observation: Observation,
    proposal: ActionProposal,
    backend: BackendName,
    reason: str,
) -> PausedFlowState:
    return PausedFlowState(
        instruction=instruction,
        observation_summary=observation.summary(),
        proposal=proposal.to_public_dict(),
        backend=backend,
        pause_reason=reason,
        timestamp=now_iso(),
    )


def write_paused_state(path: Path, state: PausedFlowState) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(state), indent=2, sort_keys=True), encoding="utf-8")


def settle_for_takeover_window(seconds: float) -> None:
    if seconds > 0:
        time.sleep(min(seconds, 2.0))
