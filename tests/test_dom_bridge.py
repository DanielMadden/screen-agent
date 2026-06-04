import json

from screen_agent.dom_bridge import read_dom_candidates, write_dom_command


def test_read_dom_candidates_from_state_file(tmp_path):
    state = tmp_path / "latest.json"
    state.write_text(
        json.dumps(
            {
                "title": "Fixture",
                "url": "https://example.test",
                "candidates": [
                    {
                        "label": "Test Button",
                        "selector": "#test-button",
                        "bounds": {"x": 1, "y": 2, "width": 3, "height": 4},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    candidates, notes = read_dom_candidates(state)

    assert notes == []
    assert candidates[0].label == "Test Button"
    assert candidates[0].metadata["selector"] == "#test-button"


def test_write_dom_command(tmp_path):
    command = tmp_path / "command.json"

    write_dom_command(command, "#test-button", target_url="fixture", target_title="Safe")

    assert json.loads(command.read_text(encoding="utf-8")) == {
        "action": "click",
        "selector": "#test-button",
        "target_title": "Safe",
        "target_url": "fixture",
    }


def test_read_dom_candidates_from_registry_target(tmp_path):
    latest = tmp_path / "latest.json"
    registry = tmp_path / "tabs.json"
    registry.write_text(
        json.dumps(
            {
                "tabs": {
                    "one": {
                        "title": "Other",
                        "url": "https://example.test/other",
                        "timestamp": "2026-06-03T00:00:00Z",
                        "candidates": [
                            {
                                "label": "Other Button",
                                "selector": "#other",
                                "bounds": {"x": 1, "y": 2, "width": 3, "height": 4},
                            }
                        ],
                    },
                    "two": {
                        "title": "Safe Fixture",
                        "url": "https://example.test/fixture",
                        "timestamp": "2026-06-03T00:00:01Z",
                        "candidates": [
                            {
                                "label": "Target Button",
                                "selector": "#target",
                                "bounds": {"x": 5, "y": 6, "width": 7, "height": 8},
                            }
                        ],
                    },
                }
            }
        ),
        encoding="utf-8",
    )

    candidates, notes = read_dom_candidates(
        latest,
        registry_path=registry,
        target_url="fixture",
        target_title="Safe",
    )

    assert notes == []
    assert candidates[0].label == "Target Button"
