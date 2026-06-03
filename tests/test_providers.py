from screen_agent.config import Settings
from screen_agent.providers import openai_status


def test_openai_provider_is_opt_in_without_key(monkeypatch, tmp_path):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    settings = Settings(
        provider="local",
        min_confidence=0.55,
        trace_path=tmp_path / "trace.jsonl",
        ollama_host="http://127.0.0.1:11434",
        openai_model="computer-use-preview",
        openai_enabled=False,
    )

    status = openai_status(settings)

    assert not status.available
    assert "OPENAI_API_KEY" in status.detail
