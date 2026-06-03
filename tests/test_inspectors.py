from screen_agent.inspectors import normalize_dom_candidates, scaled_bounds
from screen_agent.models import Bounds


def test_scaled_bounds_maps_retina_pixels_to_logical_coordinates():
    bounds = scaled_bounds(Bounds(1854, 1339, 81, 33), 0.5, 0.5)

    assert bounds == Bounds(927, 670, 40, 16)


def test_normalize_dom_candidates_requires_selector_and_label():
    candidates = normalize_dom_candidates(
        {
            "url": "https://example.test",
            "title": "Fixture",
            "candidates": [
                {
                    "label": "Save",
                    "selector": "button#save",
                    "bounds": {"x": 10, "y": 20, "width": 30, "height": 40},
                    "role": "button",
                },
                {"label": "Missing selector", "bounds": {"x": 1, "y": 1, "width": 1, "height": 1}},
            ],
        }
    )

    assert len(candidates) == 1
    assert candidates[0].metadata["selector"] == "button#save"
    assert candidates[0].source == "dom"
