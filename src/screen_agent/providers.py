"""Provider status and adapter placeholders."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass

from screen_agent.config import Settings

VISION_MODEL_HINTS = ("qwen2.5vl", "qwen2.5-vl", "qwen3-vl", "llama3.2-vision", "llava")


@dataclass(frozen=True)
class ProviderStatus:
    name: str
    available: bool
    detail: str


def ollama_status(settings: Settings) -> ProviderStatus:
    try:
        with urllib.request.urlopen(f"{settings.ollama_host}/api/tags", timeout=2) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        return ProviderStatus("ollama", False, f"Ollama unavailable at {settings.ollama_host}: {exc}")

    names = [model.get("name", "") for model in payload.get("models", [])]
    vision = [name for name in names if any(hint in name.lower() for hint in VISION_MODEL_HINTS)]
    if vision:
        return ProviderStatus("ollama", True, f"Vision-capable local model detected: {', '.join(vision)}")
    if names:
        return ProviderStatus(
            "ollama",
            True,
            "Ollama is running, but no vision model was detected. Recommended: ollama pull qwen2.5vl:latest",
        )
    return ProviderStatus("ollama", True, "Ollama is running, but no models are installed.")


def openai_status(settings: Settings) -> ProviderStatus:
    if not os.getenv("OPENAI_API_KEY"):
        return ProviderStatus("openai", False, "OPENAI_API_KEY is not set.")
    if not settings.openai_enabled:
        return ProviderStatus(
            "openai",
            False,
            "OpenAI screenshot reasoning is opt-in; set SCREEN_AGENT_ALLOW_OPENAI_SCREENSHOTS=true.",
        )
    return ProviderStatus("openai", True, f"OpenAI provider enabled with {settings.openai_model}.")


def local_status() -> ProviderStatus:
    return ProviderStatus("local", True, "Local accessibility/OCR/heuristic provider is enabled.")


def provider_statuses(settings: Settings) -> list[ProviderStatus]:
    return [local_status(), ollama_status(settings), openai_status(settings)]
