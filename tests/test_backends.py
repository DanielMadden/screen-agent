from screen_agent.backends import backend_candidates, normalize_backend, proposal_for_backend
from screen_agent.models import ActionProposal


def test_backend_candidates_auto_uses_priority_order():
    assert backend_candidates("auto") == ("dom", "accessibility", "window-vision", "cursor")


def test_normalize_backend_defaults_unknown_to_auto():
    assert normalize_backend("not-real") == "auto"
    assert normalize_backend("dom") == "dom"


def test_proposal_for_backend_sets_backend():
    proposal = ActionProposal(
        action_type="click",
        instruction="click save",
        target=None,
        coordinates=None,
        confidence=0.0,
        reason="none",
        risk_level="confirm",
        provider="local",
    )

    updated = proposal_for_backend(proposal, "accessibility")

    assert updated.backend == "accessibility"
    assert updated.instruction == proposal.instruction
