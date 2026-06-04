from screen_agent.observation import ocr_coordinate_transform


def test_ocr_coordinate_transform_defaults_without_inputs():
    assert ocr_coordinate_transform(None, (1920, 1200), None) == ((1.0, 1.0), (0, 0))
    assert ocr_coordinate_transform("missing.png", None, None) == ((1.0, 1.0), (0, 0))
