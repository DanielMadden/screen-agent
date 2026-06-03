"""Single-action execution helpers."""

from __future__ import annotations

from screen_agent.models import ActionProposal, ActionResult, Observation
from screen_agent.observation import observe
from screen_agent.safety import validate_click


def execute_click(
    proposal: ActionProposal,
    before: Observation,
    *,
    approved: bool,
    min_confidence: float,
) -> ActionResult:
    decision = validate_click(proposal, approved, min_confidence)
    if not decision.allowed:
        return ActionResult(
            executed=False,
            proposal=proposal,
            before=before.summary(),
            after=None,
            error=decision.reason,
        )

    try:
        import pyautogui  # type: ignore

        x, y = proposal.coordinates or (0, 0)
        pyautogui.click(x=x, y=y)
    except Exception as exc:
        return ActionResult(
            executed=False,
            proposal=proposal,
            before=before.summary(),
            after=None,
            error=f"click execution failed: {exc}",
        )

    after = observe(keep_artifact=False, include_ocr=False)
    return ActionResult(
        executed=True,
        proposal=proposal,
        before=before.summary(),
        after=after.summary(),
        error=None,
    )
