import json

from screen_agent.replay import plan_dom_replay


def test_plan_dom_replay_matches_selector(tmp_path):
    artifact = tmp_path / "artifact.json"
    artifact.write_text(
        json.dumps(
            {
                "command_id": "abc123",
                "selector": "#save",
                "element": {"label": "Save", "role": "button", "selector": "#save"},
            }
        ),
        encoding="utf-8",
    )
    state = tmp_path / "latest.json"
    state.write_text(
        json.dumps(
            {
                "title": "Fixture",
                "url": "https://example.test",
                "candidates": [
                    {
                        "label": "Cancel",
                        "selector": "#cancel",
                        "role": "button",
                        "bounds": {"x": 1, "y": 2, "width": 3, "height": 4},
                    },
                    {
                        "label": "Save",
                        "selector": "#save",
                        "role": "button",
                        "bounds": {"x": 5, "y": 6, "width": 7, "height": 8},
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    plan = plan_dom_replay(artifact, state)

    assert plan["dry_run"] is True
    assert plan["artifact_command_id"] == "abc123"
    assert plan["proposal"]["target"]["selector"] == "#save"
    assert plan["proposal"]["confidence"] > 0.9


def test_plan_dom_replay_returns_no_proposal_without_candidates(tmp_path):
    artifact = tmp_path / "artifact.json"
    artifact.write_text('{"selector": "#save"}', encoding="utf-8")

    plan = plan_dom_replay(artifact, tmp_path / "missing.json")

    assert plan["proposal"] is None
    assert plan["candidate_count"] == 0


def test_plan_dom_replay_matches_stable_test_id_when_selector_changes(tmp_path):
    artifact = tmp_path / "artifact.json"
    artifact.write_text(
        json.dumps(
            {
                "selector": "#old-save",
                "element": {
                    "label": "Save Draft",
                    "role": "button",
                    "testId": "save-draft",
                    "locatorCandidates": [
                        {"strategy": "test-id", "value": "save-draft", "score": 0.95}
                    ],
                },
            }
        ),
        encoding="utf-8",
    )
    state = tmp_path / "latest.json"
    state.write_text(
        json.dumps(
            {
                "title": "Fixture",
                "url": "https://example.test",
                "candidates": [
                    {
                        "label": "Archive",
                        "selector": "#archive",
                        "testId": "archive",
                        "role": "button",
                        "bounds": {"x": 1, "y": 2, "width": 3, "height": 4},
                    },
                    {
                        "label": "Save Draft",
                        "selector": "button.primary:nth-of-type(2)",
                        "testId": "save-draft",
                        "role": "button",
                        "locatorCandidates": [
                            {"strategy": "test-id", "value": "save-draft", "score": 0.95}
                        ],
                        "bounds": {"x": 5, "y": 6, "width": 7, "height": 8},
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    plan = plan_dom_replay(artifact, state)

    assert plan["proposal"]["target"]["selector"] == "button.primary:nth-of-type(2)"
