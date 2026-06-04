"""Local Chrome extension bridge for DOM target candidates."""

from __future__ import annotations

import json
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from screen_agent.inspectors import normalize_dom_candidates
from screen_agent.models import TargetCandidate


@dataclass(frozen=True)
class DomBridgeConfig:
    host: str = "127.0.0.1"
    port: int = 8765
    state_path: Path = Path(".screen-agent/dom/latest.json")
    command_path: Path = Path(".screen-agent/dom/command.json")


def read_dom_candidates(state_path: Path) -> tuple[list[TargetCandidate], list[str]]:
    if not state_path.exists():
        return [], [f"DOM bridge state not found at {state_path}; start the bridge and extension."]
    try:
        payload = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [], [f"DOM bridge state unreadable: {exc}"]
    return normalize_dom_candidates(payload), []


def write_dom_command(command_path: Path, selector: str, action: str = "click") -> None:
    command_path.parent.mkdir(parents=True, exist_ok=True)
    command_path.write_text(
        json.dumps({"action": action, "selector": selector}, sort_keys=True),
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
            _json_response(self, 200, {"ok": True})

        def do_GET(self) -> None:
            if self.path != "/command":
                _json_response(self, 404, {"ok": False, "error": "not found"})
                return
            if not config.command_path.exists():
                _json_response(self, 200, {"action": "none"})
                return
            try:
                payload = json.loads(config.command_path.read_text(encoding="utf-8"))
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
