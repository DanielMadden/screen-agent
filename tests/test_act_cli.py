from screen_agent.cli import build_parser, cmd_act


def args(*values):
    return build_parser().parse_args(["act", *values])


def test_act_requires_approval(capsys):
    result = cmd_act(args("scroll", "scroll down", "--target-title", "Fixture"))
    assert result == 3
    assert "--approve" in capsys.readouterr().out


def test_submit_requires_separate_consequential_approval(capsys):
    result = cmd_act(
        args("submit", "submit fixture", "--target-title", "Fixture", "--approve")
    )
    assert result == 3
    assert "approve-consequential" in capsys.readouterr().out


def test_navigate_rejects_non_http_url(capsys):
    result = cmd_act(
        args(
            "navigate",
            "open unsafe URL",
            "--target-title",
            "Fixture",
            "--destination-url",
            "javascript:alert(1)",
            "--approve",
        )
    )
    assert result == 2
    assert "safe absolute HTTP" in capsys.readouterr().out


def test_press_rejects_unlisted_key(capsys):
    result = cmd_act(
        args(
            "press",
            "press key",
            "--target-title",
            "Fixture",
            "--key",
            "F12",
            "--approve",
        )
    )
    assert result == 2
    assert "allowlisted" in capsys.readouterr().out


def test_press_enter_requires_consequential_approval(capsys):
    result = cmd_act(
        args(
            "press",
            "press Enter",
            "--target-title",
            "Fixture",
            "--key",
            "Enter",
            "--approve",
        )
    )
    assert result == 3
    assert "approve-consequential" in capsys.readouterr().out


def test_scroll_bounds(capsys):
    result = cmd_act(
        args(
            "scroll",
            "scroll too far",
            "--target-title",
            "Fixture",
            "--pixels",
            "99999",
            "--approve",
        )
    )
    assert result == 2
    assert "between 1 and 4000" in capsys.readouterr().out
