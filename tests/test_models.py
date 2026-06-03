from screen_agent.models import Bounds, TargetCandidate


def test_candidate_normalization_clamps_values():
    candidate = TargetCandidate(
        label="  Save  ",
        source="ocr",
        bounds=Bounds(-5, -2, 0, -1),
        confidence=1.4,
    ).normalized()

    assert candidate.label == "Save"
    assert candidate.bounds == Bounds(0, 0, 1, 1)
    assert candidate.confidence == 1.0
