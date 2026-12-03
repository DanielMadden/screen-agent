from screen_agent.cli import build_parser, cmd_act
from screen_agent.models import ActionProposal, Bounds, Observation, TargetCandidate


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


def test_approved_submit_resolves_target_without_legacy_word_block(monkeypatch, capsys):
    target = TargetCandidate(
        label="Submit Test Form",
        source="dom",
        bounds=Bounds(0, 0, 100, 30),
        confidence=1.0,
        role="button",
        metadata={"selector": "#submit", "tab_title": "Fixture"},
    )
    observation = Observation("now", None, None, [target])
    proposal = ActionProposal(
        "click",
        "submit the test form",
        target,
        target.bounds.center,
        1.0,
        "matched",
        "confirm",
        "dom",
        backend="dom",
    )
    calls = []

    def fake_propose(*_args, **kwargs):
        calls.append(kwargs)
        return observation, proposal

    monkeypatch.setattr("screen_agent.cli.propose_auto", fake_propose)
    monkeypatch.setattr("screen_agent.cli.write_dom_command", lambda *_a, **_k: "command-1")
    monkeypatch.setattr(
        "screen_agent.cli.wait_dom_command_result",
        lambda *_a, **_k: {"executed": True, "result_status": "executed"},
    )

    result = cmd_act(
        args(
            "submit",
            "submit the test form",
            "--target-title",
            "Fixture",
            "--approve",
            "--approve-consequential",
        )
    )

    assert result == 0
    assert calls[0]["enforce_instruction_safety"] is False
    assert '"executed": true' in capsys.readouterr().out
