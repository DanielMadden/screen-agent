from screen_agent.observation import ocr_coordinate_scale


def test_ocr_coordinate_scale_defaults_without_inputs():
    assert ocr_coordinate_scale(None, (1920, 1200)) == (1.0, 1.0)
    assert ocr_coordinate_scale("missing.png", None) == (1.0, 1.0)
