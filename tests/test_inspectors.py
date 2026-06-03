from screen_agent.inspectors import scaled_bounds
from screen_agent.models import Bounds


def test_scaled_bounds_maps_retina_pixels_to_logical_coordinates():
    bounds = scaled_bounds(Bounds(1854, 1339, 81, 33), 0.5, 0.5)

    assert bounds == Bounds(927, 670, 40, 16)
