from screen_agent.models import ActionProposal, Bounds, TargetCandidate
from screen_agent.safety import classify_instruction, validate_click


def proposal(confidence: float = 0.9) -> ActionProposal:
    target = TargetCandidate("Test", "manual", Bounds(10, 10, 20, 20), 1.0)
    return ActionProposal(
        action_type="click",
        instruction="click test",
        target=target,
        coordinates=(20, 20),
        confidence=confidence,
        reason="test",
        risk_level="confirm",
        provider="local",
    )


def test_classify_instruction_blocks_risky_terms():
    decision = classify_instruction("delete the selected file")
    assert not decision.allowed
    assert decision.risk_level == "blocked"


def test_validate_click_requires_approval():
    decision = validate_click(proposal(), approved=False, min_confidence=0.55)
    assert not decision.allowed
    assert "--approve" in decision.reason


def test_validate_click_refuses_low_confidence():
    decision = validate_click(proposal(confidence=0.2), approved=True, min_confidence=0.55)
    assert not decision.allowed
    assert "low-confidence" in decision.reason


def test_validate_click_allows_approved_high_confidence():
    decision = validate_click(proposal(), approved=True, min_confidence=0.55)
    assert decision.allowed
