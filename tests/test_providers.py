from screen_agent.config import Settings
from screen_agent.providers import openai_status


def test_openai_provider_is_opt_in_without_key(monkeypatch, tmp_path):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    settings = Settings(
        provider="local",
        backend="auto",
        min_confidence=0.55,
        trace_path=tmp_path / "trace.jsonl",
        paused_state_path=tmp_path / "paused.json",
        dom_state_path=tmp_path / "dom.json",
        dom_registry_path=tmp_path / "tabs.json",
        dom_result_timeout_seconds=2.0,
        dom_artifact_detail="minimal",
        dom_sensitive_domains=(),
        dom_registry_max_age_seconds=30,
        ollama_host="http://127.0.0.1:11434",
        openai_model="computer-use-preview",
        openai_enabled=False,
        lease_takeover_pixels=24,
        lease_takeover_seconds=0.8,
    )

    status = openai_status(settings)

    assert not status.available
    assert "OPENAI_API_KEY" in status.detail
