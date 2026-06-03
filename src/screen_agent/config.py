"""Runtime configuration for screen-agent."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    provider: str
    min_confidence: float
    trace_path: Path
    ollama_host: str
    openai_model: str
    openai_enabled: bool


def load_settings() -> Settings:
    load_dotenv()
    return Settings(
        provider=os.getenv("SCREEN_AGENT_PROVIDER", "local"),
        min_confidence=float(os.getenv("SCREEN_AGENT_MIN_CONFIDENCE", "0.55")),
        trace_path=Path(os.getenv("SCREEN_AGENT_TRACE_PATH", ".screen-agent/traces.jsonl")),
        ollama_host=os.getenv("SCREEN_AGENT_OLLAMA_HOST", "http://127.0.0.1:11434"),
        openai_model=os.getenv("SCREEN_AGENT_OPENAI_MODEL", "computer-use-preview"),
        openai_enabled=os.getenv("SCREEN_AGENT_ALLOW_OPENAI_SCREENSHOTS", "").lower()
        in {"1", "true", "yes"},
    )
