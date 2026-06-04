"""Local Chrome extension bridge for DOM target candidates."""

from __future__ import annotations

import json
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from screen_agent.inspectors import normalize_dom_candidates
from screen_agent.models import TargetCandidate


@dataclass(frozen=True)
class DomBridgeConfig:
    host: str = "127.0.0.1"
    port: int = 8765
    state_path: Path = Path(".screen-agent/dom/latest.json")
    registry_path: Path = Path(".screen-agent/dom/tabs.json")
    command_path: Path = Path(".screen-agent/dom/command.json")


def _target_key(payload: dict[str, Any]) -> str:
    return f"{payload.get('url') or ''}::{payload.get('title') or ''}"


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _matches_target(payload: dict[str, Any], target_url: str | None, target_title: str | None) -> bool:
    url = str(payload.get("url") or "")
    title = str(payload.get("title") or "")
    return bool(
        (target_url is None or target_url in url)
        and (target_title is None or target_title.lower() in title.lower())
    )


def _legacy_queryless_request_matches(config: DomBridgeConfig, payload: dict[str, Any]) -> bool:
    if not config.state_path.exists():
        return False
    try:
        latest = _read_json(config.state_path)
    except (OSError, json.JSONDecodeError):
        return False
    return _matches_target(latest, payload.get("target_url"), payload.get("target_title"))


def read_dom_candidates(
    state_path: Path,
    *,
    registry_path: Path | None = None,
    target_url: str | None = None,
    target_title: str | None = None,
) -> tuple[list[TargetCandidate], list[str]]:
    if target_url or target_title:
        if registry_path is None or not registry_path.exists():
            return [], [f"DOM bridge registry not found at {registry_path}; wait for extension reports."]
        try:
            registry = _read_json(registry_path)
        except (OSError, json.JSONDecodeError) as exc:
            return [], [f"DOM bridge registry unreadable: {exc}"]
        matches = [
            payload
            for payload in registry.get("tabs", {}).values()
            if isinstance(payload, dict) and _matches_target(payload, target_url, target_title)
        ]
        if not matches:
            return [], [f"No DOM tab matched url={target_url!r} title={target_title!r}."]
        matches.sort(key=lambda item: str(item.get("timestamp") or ""), reverse=True)
        return normalize_dom_candidates(matches[0]), []

    if not state_path.exists():
        return [], [f"DOM bridge state not found at {state_path}; start the bridge and extension."]
    try:
        payload = _read_json(state_path)
    except (OSError, json.JSONDecodeError) as exc:
        return [], [f"DOM bridge state unreadable: {exc}"]
    return normalize_dom_candidates(payload), []


def write_dom_command(
    command_path: Path,
    selector: str,
    action: str = "click",
    *,
    target_url: str | None = None,
    target_title: str | None = None,
) -> None:
    command_path.parent.mkdir(parents=True, exist_ok=True)
    command_path.write_text(
        json.dumps(
            {
                "action": action,
                "selector": selector,
                "target_url": target_url,
                "target_title": target_title,
            },
            sort_keys=True,
        ),
        encoding="utf-8",
    )


def _json_response(handler: BaseHTTPRequestHandler, status: int, payload: dict[str, Any]) -> None:
    body = json.dumps(payload).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Access-Control-Allow-Origin", "*")
    handler.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
    handler.send_header("Access-Control-Allow-Headers", "Content-Type")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def make_handler(config: DomBridgeConfig) -> type[BaseHTTPRequestHandler]:
    class DomBridgeHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            return

        def do_OPTIONS(self) -> None:
            _json_response(self, 204, {})

        def do_POST(self) -> None:
            if self.path != "/report":
                _json_response(self, 404, {"ok": False, "error": "not found"})
                return
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            try:
                payload = json.loads(raw.decode("utf-8"))
            except json.JSONDecodeError:
                _json_response(self, 400, {"ok": False, "error": "invalid json"})
                return
            config.state_path.parent.mkdir(parents=True, exist_ok=True)
            config.state_path.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
            registry: dict[str, Any] = {"tabs": {}}
            if config.registry_path.exists():
                try:
                    registry = _read_json(config.registry_path)
                except (OSError, json.JSONDecodeError):
                    registry = {"tabs": {}}
            tabs = registry.setdefault("tabs", {})
            if isinstance(tabs, dict):
                tabs[_target_key(payload)] = payload
            config.registry_path.parent.mkdir(parents=True, exist_ok=True)
            config.registry_path.write_text(json.dumps(registry, sort_keys=True), encoding="utf-8")
            _json_response(self, 200, {"ok": True})

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path != "/command":
                _json_response(self, 404, {"ok": False, "error": "not found"})
                return
            if not config.command_path.exists():
                _json_response(self, 200, {"action": "none"})
                return
            try:
                payload = json.loads(config.command_path.read_text(encoding="utf-8"))
                query = parse_qs(parsed.query)
                requester = {
                    "url": (query.get("url") or [""])[0],
                    "title": (query.get("title") or [""])[0],
                }
                matches_requester = _matches_target(
                    requester,
                    payload.get("target_url"),
                    payload.get("target_title"),
                )
                legacy_match = not requester["url"] and not requester["title"] and _legacy_queryless_request_matches(
                    config,
                    payload,
                )
                if not matches_requester and not legacy_match:
                    _json_response(self, 200, {"action": "none"})
                    return
                config.command_path.unlink(missing_ok=True)
            except (OSError, json.JSONDecodeError) as exc:
                _json_response(self, 500, {"ok": False, "error": str(exc)})
                return
            _json_response(self, 200, payload)

    return DomBridgeHandler


def serve_dom_bridge(config: DomBridgeConfig) -> None:
    server = ThreadingHTTPServer((config.host, config.port), make_handler(config))
    print(f"screen-agent DOM bridge listening on http://{config.host}:{config.port}")
    print("Install/load extension/chrome-extension, then keep this process running.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nscreen-agent DOM bridge stopped.")
    finally:
        server.server_close()
