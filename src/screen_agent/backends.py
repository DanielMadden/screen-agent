"""Action backend selection, proposal, and execution."""

from __future__ import annotations

import subprocess
from pathlib import Path
import json
from dataclasses import asdict
from typing import Protocol

from screen_agent.actions import execute_click
from screen_agent.config import Settings
from screen_agent.capture import capture_screen, cleanup_capture
from screen_agent.dom_bridge import read_dom_candidates, wait_dom_command_result, write_dom_command
from screen_agent.lease import (
    create_lease,
    notify_control_returned,
    paused_state,
    pointer_position,
    request_cursor_lease,
    settle_for_takeover_window,
    user_took_over,
    write_paused_state,
)
from screen_agent.models import ActionProposal, ActionResult, BackendName, Observation, now_iso
from screen_agent.observation import observe
from screen_agent.ollama_vision import propose_with_ollama_vision
from screen_agent.planner import propose_click

BACKEND_PRIORITY: tuple[BackendName, ...] = ("dom", "accessibility", "window-vision", "cursor")


class ActionBackend(Protocol):
    name: BackendName

    def inspect(self) -> Observation: ...
    def propose(self, instruction: str) -> tuple[Observation, ActionProposal]: ...
    def execute(self, proposal: ActionProposal, observation: Observation, approved: bool) -> ActionResult: ...


def normalize_backend(name: str | None) -> BackendName:
    if name in {"auto", "dom", "accessibility", "window-vision", "cursor"}:
        return name  # type: ignore[return-value]
    return "auto"


def backend_candidates(requested: BackendName) -> tuple[BackendName, ...]:
    if requested == "auto":
        return BACKEND_PRIORITY
    return (requested,)


def observation_from_candidates(candidates: list, notes: list[str], backend: BackendName) -> Observation:
    return Observation(
        timestamp=now_iso(),
        active_app=None,
        screen_size=None,
        candidates=candidates,
        capture_mode="screen",
        active_window=None,
        notes=notes,
    )


def propose_for_backend(
    instruction: str,
    backend: BackendName,
    settings: Settings,
    *,
    keep_artifact: bool = False,
    include_ocr: bool = True,
    window_id: int | None = None,
    target_url: str | None = None,
    target_title: str | None = None,
    enforce_instruction_safety: bool = True,
) -> tuple[Observation, ActionProposal]:
    if backend == "dom":
        candidates, notes = read_dom_candidates(
            settings.dom_state_path,
            registry_path=settings.dom_registry_path,
            target_url=target_url,
            target_title=target_title,
            max_age_seconds=settings.dom_registry_max_age_seconds,
        )
        observation = observation_from_candidates(candidates, notes, "dom")
        proposal = propose_click(
            instruction,
            observation,
            provider="dom",
            enforce_instruction_safety=enforce_instruction_safety,
        )
        return observation, proposal_for_backend(proposal, "dom")

    if backend == "accessibility":
        observation = observe(
            keep_artifact=False,
            include_ocr=False,
            include_accessibility=True,
            capture_mode="screen",
            window_id=window_id,
        )
        proposal = propose_click(
            instruction,
            observation,
            provider="accessibility",
            enforce_instruction_safety=enforce_instruction_safety,
        )
        return observation, proposal_for_backend(proposal, "accessibility")

    if backend == "window-vision":
        capture = capture_screen(keep_artifact=True, mode="active-window", window_id=window_id)
        screenshot_path = Path(capture.screenshot_path) if capture.screenshot_path else None
        observation = observe(
            keep_artifact=keep_artifact,
            include_ocr=include_ocr,
            include_accessibility=False,
            capture_mode="active-window",
            window_id=window_id,
        )
        if settings.provider == "ollama-vision":
            proposal, notes = propose_with_ollama_vision(instruction, observation, screenshot_path, settings)
            observation.notes.extend(notes)
            cleanup_capture(capture.screenshot_path, keep_artifact=keep_artifact)
            if proposal:
                return observation, proposal_for_backend(proposal, "window-vision")
        cleanup_capture(capture.screenshot_path, keep_artifact=keep_artifact)
        proposal = propose_click(
            instruction,
            observation,
            provider="window-vision",
            enforce_instruction_safety=enforce_instruction_safety,
        )
        return observation, proposal_for_backend(proposal, "window-vision")

    observation = observe(
        keep_artifact=keep_artifact,
        include_ocr=include_ocr,
        include_accessibility=True,
        capture_mode="screen",
        window_id=window_id,
    )
    proposal = propose_click(
        instruction,
        observation,
        provider="cursor",
        enforce_instruction_safety=enforce_instruction_safety,
    )
    return observation, proposal_for_backend(proposal, "cursor")


def proposal_for_backend(proposal: ActionProposal, backend: BackendName) -> ActionProposal:
    return ActionProposal(
        action_type=proposal.action_type,
        instruction=proposal.instruction,
        target=proposal.target,
        coordinates=proposal.coordinates,
        confidence=proposal.confidence,
        reason=proposal.reason,
        risk_level=proposal.risk_level,
        provider=proposal.provider,
        backend=backend,
        approval_required=proposal.approval_required,
    )


def propose_auto(
    instruction: str,
    requested_backend: BackendName,
    settings: Settings,
    *,
    keep_artifact: bool = False,
    include_ocr: bool = True,
    window_id: int | None = None,
    target_url: str | None = None,
    target_title: str | None = None,
    enforce_instruction_safety: bool = True,
) -> tuple[Observation, ActionProposal]:
    last_observation: Observation | None = None
    last_proposal: ActionProposal | None = None
    for backend in backend_candidates(requested_backend):
        observation, proposal = propose_for_backend(
            instruction,
            backend,
            settings,
            keep_artifact=keep_artifact,
            include_ocr=include_ocr,
            window_id=window_id,
            target_url=target_url,
            target_title=target_title,
            enforce_instruction_safety=enforce_instruction_safety,
        )
        last_observation, last_proposal = observation, proposal
        if proposal.target is not None and proposal.risk_level != "blocked":
            return observation, proposal
    assert last_observation is not None and last_proposal is not None
    return last_observation, last_proposal


def execute_dom(
    proposal: ActionProposal,
    observation: Observation,
    settings: Settings,
    *,
    target_url: str | None = None,
    target_title: str | None = None,
    keep_artifact: bool = False,
) -> ActionResult:
    selector = proposal.target.metadata.get("selector") if proposal.target else None
    if not selector:
        return ActionResult(
            False,
            proposal,
            observation.summary(),
            None,
            "DOM target has no selector.",
        )
    metadata = proposal.target.metadata if proposal.target else {}
    target = None
    if proposal.target:
        target = {
            "label": proposal.target.label,
            "source": proposal.target.source,
            "role": proposal.target.role,
            "bounds": asdict(proposal.target.bounds),
            "confidence": proposal.target.confidence,
            "metadata": {
                "selector": metadata.get("selector"),
                "tab_url": metadata.get("tab_url"),
                "tab_title": metadata.get("tab_title"),
            },
        }
    command_path = settings.dom_state_path.parent / "command.json"
    command_id = write_dom_command(
        command_path,
        selector,
        target_url=target_url or metadata.get("tab_url"),
        target_title=target_title or metadata.get("tab_title"),
        keep_artifact=keep_artifact,
        artifact_detail=settings.dom_artifact_detail,
        target=target,
    )
    result = wait_dom_command_result(
        command_path,
        command_id,
        settings.dom_result_timeout_seconds,
    )
    after: dict[str, object] = {
        "backend": "dom",
        "command_id": command_id,
    }
    if result:
        after.update(
            {
                "queued": False,
                "result_status": result.get("result_status"),
                "clicked": result.get("clicked"),
                "artifact_path": result.get("artifact_path"),
            }
        )
        return ActionResult(
            bool(result.get("clicked")),
            proposal,
            observation.summary(),
            after,
            None if result.get("clicked") else str(result.get("error") or "DOM click was not executed."),
        )
    after.update(
        {
            "queued": True,
            "result_status": "timeout",
        }
    )
    if keep_artifact:
        after["artifact_note"] = (
            "Chrome extension did not confirm the DOM click before the timeout."
        )
    return ActionResult(
        False,
        proposal,
        observation.summary(),
        after,
        "Timed out waiting for Chrome extension DOM click confirmation.",
    )


def execute_accessibility(proposal: ActionProposal, observation: Observation) -> ActionResult:
    label = proposal.target.label if proposal.target else ""
    if not label:
        return ActionResult(False, proposal, observation.summary(), None, "Accessibility target has no label.")
    script = f"""
tell application "System Events"
  set frontProc to first process whose frontmost is true
  repeat with w in windows of frontProc
    repeat with e in entire contents of w
      try
        if (name of e as text) is {json.dumps(label)} then
          click e
          return "clicked"
        end if
      end try
    end repeat
  end repeat
end tell
return "not found"
"""
    try:
        result = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=5)
    except (subprocess.SubprocessError, FileNotFoundError) as exc:
        return ActionResult(False, proposal, observation.summary(), None, f"Accessibility click failed: {exc}")
    if result.returncode == 0 and "clicked" in result.stdout:
        after = observe(keep_artifact=False, include_ocr=False)
        return ActionResult(True, proposal, observation.summary(), after.summary(), None)
    return ActionResult(False, proposal, observation.summary(), None, result.stderr.strip() or "Target not found.")


def execute_with_backend(
    proposal: ActionProposal,
    observation: Observation,
    *,
    approved: bool,
    settings: Settings,
    lease: bool,
    target_url: str | None = None,
    target_title: str | None = None,
    keep_artifact: bool = False,
) -> ActionResult:
    if proposal.backend == "dom":
        if not approved:
            return ActionResult(False, proposal, observation.summary(), None, "Refusing DOM action without --approve.")
        return execute_dom(
            proposal,
            observation,
            settings,
            target_url=target_url,
            target_title=target_title,
            keep_artifact=keep_artifact,
        )
    if proposal.backend == "accessibility":
        if not approved:
            return ActionResult(
                False,
                proposal,
                observation.summary(),
                None,
                "Refusing accessibility action without --approve.",
            )
        return execute_accessibility(proposal, observation)
    if proposal.backend == "cursor" or proposal.backend == "window-vision":
        if lease and not request_cursor_lease(proposal):
            return ActionResult(False, proposal, observation.summary(), None, "Cursor lease was not granted.")
        control_lease = create_lease(proposal, observation, "cursor")
        start = pointer_position()
        result = execute_click(
            proposal,
            observation,
            approved=approved,
            min_confidence=settings.min_confidence,
        )
        settle_for_takeover_window(settings.lease_takeover_seconds)
        end = pointer_position()
        if user_took_over(
            start,
            end,
            expected_end=proposal.coordinates,
            threshold_pixels=settings.lease_takeover_pixels,
        ):
            state = paused_state(
                proposal.instruction,
                observation,
                proposal,
                "cursor",
                "User movement detected during cursor lease.",
            )
            write_paused_state(settings.paused_state_path, state)
            result = ActionResult(
                False,
                proposal,
                observation.summary(),
                None,
                f"Paused: user takeover detected. State saved to {settings.paused_state_path}.",
            )
        if lease:
            notify_control_returned()
        _ = control_lease
        return result
    return ActionResult(False, proposal, observation.summary(), None, f"Unsupported backend: {proposal.backend}")
