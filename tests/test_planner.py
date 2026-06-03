from screen_agent.models import Bounds, Observation, TargetCandidate
from screen_agent.planner import propose_click, score_candidate


def observation_with_candidates(*candidates: TargetCandidate) -> Observation:
    return Observation(
        timestamp="2026-06-03T00:00:00Z",
        active_app="Fixture",
        screen_size=(800, 600),
        candidates=list(candidates),
    )


def test_planner_prefers_accessibility_match():
    target = TargetCandidate("Test Button", "accessibility", Bounds(10, 20, 100, 40), 0.9)
    other = TargetCandidate("Other", "ocr", Bounds(200, 20, 100, 40), 0.99)

    proposal = propose_click("click the test button", observation_with_candidates(other, target))

    assert proposal.target == target
    assert proposal.coordinates == (60, 40)
    assert proposal.confidence >= 0.55


def test_score_candidate_handles_empty_labels():
    candidate = TargetCandidate("", "ocr", Bounds(0, 0, 1, 1), 1.0)
    assert score_candidate("click save", candidate) >= 0.0


def test_planner_blocks_risky_instruction():
    target = TargetCandidate("Submit", "accessibility", Bounds(10, 20, 100, 40), 0.9)

    proposal = propose_click("submit the form", observation_with_candidates(target))

    assert proposal.risk_level == "blocked"
    assert proposal.target is None
