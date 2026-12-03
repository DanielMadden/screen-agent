from screen_agent.cli import cmd_bridge


def test_cmd_bridge_honors_dom_state_env(monkeypatch, tmp_path):
    captured = {}

    def fake_serve(config):
        captured["config"] = config

    monkeypatch.setattr("screen_agent.cli.serve_dom_bridge", fake_serve)
    monkeypatch.setenv("SCREEN_AGENT_DOM_STATE_PATH", str(tmp_path / "dom" / "latest.json"))
    monkeypatch.setenv("SCREEN_AGENT_DOM_REGISTRY_PATH", str(tmp_path / "dom" / "tabs.json"))

    args = type(
        "Args",
        (),
        {
            "host": "127.0.0.1",
            "port": 9999,
            "sensitive_domain": ["example.test"],
            "allow_unsafe_test_clients": False,
        },
    )()

    assert cmd_bridge(args) == 0
    config = captured["config"]
    assert config.state_path == tmp_path / "dom" / "latest.json"
    assert config.registry_path == tmp_path / "dom" / "tabs.json"
    assert config.command_path == tmp_path / "dom" / "command.json"
    assert config.artifact_dir == tmp_path / "artifacts" / "dom-clicks"
    assert "example.test" in config.sensitive_domains
