from screen_agent.logging import proposal_trace
from screen_agent.models import ActionProposal, Bounds, TargetCandidate


def test_proposal_trace_redacts_label_and_screenshot_content():
    target = TargetCandidate("Sensitive Button Text", "ocr", Bounds(1, 2, 3, 4), 0.8)
    proposal = ActionProposal(
        action_type="click",
        instruction="click sensitive",
        target=target,
        coordinates=(2, 4),
        confidence=0.7,
        reason="test",
        risk_level="confirm",
        provider="local",
    )

    trace = proposal_trace(proposal, approved=False)

    assert "Sensitive Button Text" not in str(trace)
    assert trace["target"]["source"] == "ocr"
    assert trace["target"]["bounds"] == {"x": 1, "y": 2, "width": 3, "height": 4}
