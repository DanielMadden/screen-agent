from screen_agent.lease import distance, paused_state, user_took_over
from screen_agent.models import ActionProposal, Observation


def test_user_took_over_ignores_expected_pointer_end():
    assert not user_took_over((0, 0), (100, 100), expected_end=(100, 100), threshold_pixels=24)


def test_user_took_over_allows_small_bumps():
    assert not user_took_over((50, 50), (55, 55), threshold_pixels=24)
    assert user_took_over((50, 50), (100, 100), threshold_pixels=24)


def test_distance_is_euclidean():
    assert distance((0, 0), (3, 4)) == 5


def test_paused_state_stores_last_step_only():
    observation = Observation(
        timestamp="now",
        active_app="Fixture",
        screen_size=(100, 100),
        candidates=[],
    )
    proposal = ActionProposal(
        action_type="click",
        instruction="click test",
        target=None,
        coordinates=None,
        confidence=0.0,
        reason="none",
        risk_level="confirm",
        provider="local",
        backend="cursor",
    )

    state = paused_state("click test", observation, proposal, "cursor", "user takeover")

    assert state.instruction == "click test"
    assert state.observation_summary["candidate_count"] == 0
    assert state.pause_reason == "user takeover"
