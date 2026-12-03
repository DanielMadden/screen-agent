"""Local Chrome extension bridge for DOM target candidates."""

from __future__ import annotations

import json
import re
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse, urlunparse

from screen_agent.inspectors import normalize_dom_candidates
from screen_agent.models import TargetCandidate, now_iso

ARTIFACT_SCHEMA_VERSION = 1
MAX_STRING_LENGTH = 240
MAX_LIST_ITEMS = 20
MAX_DICT_ITEMS = 40
MAX_POST_BYTES = 128 * 1024
BRIDGE_HEADER = "X-Screen-Agent-Bridge"
BRIDGE_HEADER_VALUE = "extension-v1"


@dataclass(frozen=True)
class DomBridgeConfig:
    host: str = "127.0.0.1"
    port: int = 8765
    state_path: Path = Path(".screen-agent/dom/latest.json")
    registry_path: Path = Path(".screen-agent/dom/tabs.json")
    command_path: Path = Path(".screen-agent/dom/command.json")
    artifact_dir: Path = Path(".screen-agent/artifacts/dom-clicks")
    allow_unsafe_test_clients: bool = False
    sensitive_domains: tuple[str, ...] = (
        "1password.com",
        "account.apple.com",
        "accounts.google.com",
        "auth0.com",
        "bankofamerica.com",
        "bitwarden.com",
        "chase.com",
        "dashlane.com",
        "duo.com",
        "id.me",
        "lastpass.com",
        "login.microsoftonline.com",
        "okta.com",
        "paypal.com",
        "stripe.com",
        "wellsfargo.com",
    )


def pending_path_for(command_path: Path) -> Path:
    return command_path.parent / "pending.json"


def result_path_for(command_path: Path, command_id: str) -> Path:
    safe_id = re.sub(r"[^0-9A-Za-z_-]+", "", command_id)[:48]
    return command_path.parent / "results" / f"{safe_id}.json"


def _target_key(payload: dict[str, Any]) -> str:
    return f"{payload.get('url') or ''}::{payload.get('title') or ''}"


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _timestamp_age_seconds(value: Any) -> float | None:
    if not value:
        return None
    try:
        timestamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return (datetime.now(UTC) - timestamp.astimezone(UTC)).total_seconds()


def _is_fresh(payload: dict[str, Any], max_age_seconds: float | None) -> bool:
    if max_age_seconds is None:
        return True
    age = _timestamp_age_seconds(payload.get("timestamp"))
    return age is not None and age <= max_age_seconds


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(f"{path.suffix}.tmp")
    temporary.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    temporary.replace(path)
    path.chmod(0o600)


def _matches_target(payload: dict[str, Any], target_url: str | None, target_title: str | None) -> bool:
    url = str(payload.get("url") or "")
    title = str(payload.get("title") or "")
    url_matches = True
    if target_url is not None:
        expected = urlparse(target_url)
        actual = urlparse(url)
        if expected.scheme and expected.hostname:
            url_matches = bool(
                actual.scheme == expected.scheme
                and actual.hostname == expected.hostname
                and actual.port == expected.port
                and (not expected.path or actual.path.startswith(expected.path))
            )
        else:
            url_matches = target_url in url
    return bool(
        url_matches
        and (target_title is None or target_title.lower() in title.lower())
    )


def _redact_url(value: Any, *, detail: str) -> str | None:
    if not value:
        return None
    parsed = urlparse(str(value))
    if not parsed.scheme or not parsed.netloc:
        return _clean_string(value)
    query = parsed.query if detail == "debug" else ""
    fragment = parsed.fragment if detail == "debug" else ""
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", query, fragment))


def _is_sensitive_url(value: Any, sensitive_domains: tuple[str, ...]) -> bool:
    if not value:
        return False
    host = urlparse(str(value)).netloc.lower()
    return any(host == domain or host.endswith(f".{domain}") for domain in sensitive_domains)


def _clean_string(value: Any, limit: int = MAX_STRING_LENGTH) -> str | None:
    if value is None:
        return None
    text = re.sub(r"\s+", " ", str(value)).strip()
    if not text:
        return None
    secret_patterns = [
        r"(?i)(api[_-]?key|token|secret|password|passcode)=([^&\s]+)",
        r"(?i)(bearer\s+)[A-Za-z0-9._-]+",
    ]
    for pattern in secret_patterns:
        text = re.sub(pattern, r"\1[REDACTED]", text)
    return text[:limit]


def _clean_bounds(value: Any) -> dict[str, int] | None:
    if not isinstance(value, dict):
        return None
    cleaned: dict[str, int] = {}
    for key in ("x", "y", "width", "height"):
        try:
            cleaned[key] = int(round(float(value.get(key, 0))))
        except (TypeError, ValueError):
            cleaned[key] = 0
    return cleaned


def _clean_list(values: Any) -> list[Any]:
    if not isinstance(values, list):
        return []
    return [_clean_value(item) for item in values[:MAX_LIST_ITEMS]]


def _clean_dict(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    cleaned: dict[str, Any] = {}
    for key, item in list(value.items())[:MAX_DICT_ITEMS]:
        clean_key = _clean_string(key, 80)
        if clean_key:
            cleaned[clean_key] = _clean_value(item)
    return cleaned


def _clean_value(value: Any) -> Any:
    if isinstance(value, dict):
        return _clean_dict(value)
    if isinstance(value, list):
        return _clean_list(value)
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return _clean_string(value)


def _clean_element(element: Any, *, detail: str) -> dict[str, Any] | None:
    if not isinstance(element, dict):
        return None
    allowed = {
        "label",
        "selector",
        "tag",
        "role",
        "id",
        "classes",
        "ariaLabel",
        "title",
        "testId",
        "bounds",
        "visible",
        "enabled",
        "inViewport",
        "inputType",
        "locatorCandidates",
        "viewport",
        "scroll",
    }
    if detail == "debug":
        allowed.update({"ancestry"})
    cleaned = {key: _clean_value(element.get(key)) for key in allowed if key in element}
    if "bounds" in cleaned:
        cleaned["bounds"] = _clean_bounds(element.get("bounds"))
    return cleaned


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
    max_age_seconds: float | None = None,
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
            if isinstance(payload, dict)
            and _matches_target(payload, target_url, target_title)
            and _is_fresh(payload, max_age_seconds)
        ]
        if not matches:
            return [], [
                (
                    f"No fresh DOM tab matched url={target_url!r} title={target_title!r} "
                    f"within {max_age_seconds:g}s."
                )
                if max_age_seconds is not None
                else f"No DOM tab matched url={target_url!r} title={target_title!r}."
            ]
        matches.sort(key=lambda item: str(item.get("timestamp") or ""), reverse=True)
        selected = matches[0]
        notes = []
        title = _clean_string(selected.get("title"))
        if title:
            notes.append(f"dom_page_title={title}")
        command_id = selected.get("last_command_id")
        if isinstance(command_id, str) and command_id:
            notes.append(f"dom_report_command_id={command_id}")
        return normalize_dom_candidates(selected), notes

    if not state_path.exists():
        return [], [f"DOM bridge state not found at {state_path}; start the bridge and extension."]
    try:
        payload = _read_json(state_path)
    except (OSError, json.JSONDecodeError) as exc:
        return [], [f"DOM bridge state unreadable: {exc}"]
    notes = []
    title = _clean_string(payload.get("title"))
    if title:
        notes.append(f"dom_page_title={title}")
    command_id = payload.get("last_command_id")
    if isinstance(command_id, str) and command_id:
        notes.append(f"dom_report_command_id={command_id}")
    return normalize_dom_candidates(payload), notes


def write_dom_command(
    command_path: Path,
    selector: str | None,
    action: str = "click",
    *,
    target_url: str | None = None,
    target_title: str | None = None,
    keep_artifact: bool = False,
    artifact_detail: str = "minimal",
    target: dict[str, Any] | None = None,
    value: str | None = None,
    key: str | None = None,
    direction: str | None = None,
    pixels: int | None = None,
    destination_url: str | None = None,
    allow_consequential: bool = False,
) -> str:
    supported = {"click", "type", "select", "scroll", "press", "navigate", "submit"}
    if action not in supported:
        raise ValueError(f"unsupported DOM action: {action}")
    if action in {"click", "type", "select", "press", "submit"} and not selector:
        raise ValueError(f"{action} requires a selector")
    if action in {"type", "select"} and value is None:
        raise ValueError(f"{action} requires a value")
    if action not in {"type", "select"} and value is not None:
        raise ValueError(f"{action} does not accept a value")
    if action == "press" and not key:
        raise ValueError("press requires a key")
    if action != "press" and key is not None:
        raise ValueError(f"{action} does not accept a key")
    if action == "scroll":
        if direction not in {"up", "down"} or not isinstance(pixels, int) or not 1 <= pixels <= 4000:
            raise ValueError("scroll requires direction up/down and pixels from 1 to 4000")
    elif direction is not None or pixels is not None:
        raise ValueError(f"{action} does not accept scroll parameters")
    if action == "navigate":
        parsed_destination = urlparse(destination_url or "")
        if (
            parsed_destination.scheme not in {"http", "https"}
            or not parsed_destination.hostname
            or parsed_destination.username
        ):
            raise ValueError("navigate requires a safe absolute HTTP(S) destination")
    elif destination_url is not None:
        raise ValueError(f"{action} does not accept destination_url")
    command_path.parent.mkdir(parents=True, exist_ok=True)
    command_id = uuid.uuid4().hex
    payload: dict[str, Any] = {
        "action": action,
        "artifact_requested": keep_artifact,
        "artifact_detail": artifact_detail if artifact_detail == "debug" else "minimal",
        "command_id": command_id,
        "created_at": now_iso(),
        "selector": selector,
        "target": _clean_dict(target) if keep_artifact and target else None,
        "target_url": target_url,
        "target_title": target_title,
        "allow_consequential": allow_consequential,
    }
    optional = {
        "value": value,
        "key": key,
        "direction": direction,
        "pixels": pixels,
        "destination_url": destination_url,
    }
    payload.update({field: item for field, item in optional.items() if item is not None})
    pending_path = pending_path_for(command_path)
    pending: dict[str, Any] = {"commands": {}}
    if pending_path.exists():
        try:
            pending = _read_json(pending_path)
        except (OSError, json.JSONDecodeError):
            pending = {"commands": {}}
    commands = pending.setdefault("commands", {})
    if isinstance(commands, dict):
        safe_payload = {field: item for field, item in payload.items() if field != "value"}
        if value is not None:
            safe_payload["value_present"] = True
        commands[command_id] = {
            **safe_payload,
            "status": "queued",
            "result_path": str(result_path_for(command_path, command_id)),
        }
    _write_json_atomic(pending_path, pending)
    _write_json_atomic(command_path, payload)
    return command_id


def cancel_dom_command(command_path: Path, command_id: str) -> None:
    """Remove an undelivered command and its redacted registry entry."""
    if command_path.exists():
        try:
            payload = _read_json(command_path)
        except (OSError, json.JSONDecodeError):
            payload = {}
        if payload.get("command_id") == command_id:
            command_path.unlink(missing_ok=True)
    pending_path = pending_path_for(command_path)
    if pending_path.exists():
        try:
            pending = _read_json(pending_path)
        except (OSError, json.JSONDecodeError):
            pending = {}
        commands = pending.get("commands")
        if isinstance(commands, dict):
            commands.pop(command_id, None)
            _write_json_atomic(pending_path, pending)


def _safe_artifact_name(command_id: str | None) -> str:
    timestamp = re.sub(r"[^0-9A-Za-z]+", "-", now_iso()).strip("-")
    safe_id = re.sub(r"[^0-9A-Za-z_-]+", "", command_id or "unknown")[:48] or "unknown"
    return f"dom-click-{timestamp}-{safe_id}.json"


def record_dom_command_result(config: DomBridgeConfig, payload: dict[str, Any]) -> Path | None:
    command_id = payload.get("command_id")
    if not isinstance(command_id, str) or not command_id:
        raise ValueError("command result is missing command_id")
    pending_path = pending_path_for(config.command_path)
    if not pending_path.exists():
        raise ValueError("no pending DOM command registry exists")
    pending = _read_json(pending_path)
    commands = pending.get("commands")
    if not isinstance(commands, dict) or command_id not in commands:
        raise ValueError("command_id is not pending")
    command = commands[command_id]
    if not isinstance(command, dict):
        raise ValueError("pending command is malformed")
    if payload.get("selector") != command.get("selector"):
        raise ValueError("command result selector does not match pending command")
    if payload.get("action") != command.get("action"):
        raise ValueError("command result action does not match pending command")

    detail = str(command.get("artifact_detail") or "minimal")
    if detail != "debug":
        detail = "minimal"
    executed = bool(payload.get("executed", payload.get("clicked")))
    result_status = str(payload.get("result_status") or ("clicked" if executed else "failed"))
    sensitive_url = _is_sensitive_url(
        command.get("target_url") or payload.get("target_url"),
        config.sensitive_domains,
    )
    result = {
        "schema_version": ARTIFACT_SCHEMA_VERSION,
        "artifact_type": (
            "dom-click-result" if payload.get("action") == "click" else "dom-action-result"
        ),
        "timestamp": now_iso(),
        "backend": "dom",
        "command_id": command_id,
        "artifact_detail": detail,
        "action": payload.get("action"),
        "selector": _clean_string(payload.get("selector")),
        "target_url": _redact_url(payload.get("target_url"), detail=detail),
        "target_title": "[REDACTED]" if sensitive_url else _clean_string(payload.get("target_title")),
        "target": None if sensitive_url else _clean_dict(payload.get("target")),
        "executed": executed,
        "clicked": bool(payload.get("clicked", executed if payload.get("action") == "click" else False)),
        "element": None if sensitive_url else _clean_element(payload.get("element"), detail=detail),
        "error": _clean_string(payload.get("error")),
        "result_status": result_status,
        "reported_at": _clean_string(payload.get("reported_at")),
        "created_at": command.get("created_at"),
        "artifact_suppressed": sensitive_url,
    }
    artifact_path = None
    if command.get("artifact_requested") and not sensitive_url:
        config.artifact_dir.mkdir(parents=True, exist_ok=True)
        artifact_path = config.artifact_dir / _safe_artifact_name(command_id)
        result["artifact_path"] = str(artifact_path)
        _write_json_atomic(artifact_path, result)

    result_path = result_path_for(config.command_path, command_id)
    result["artifact_path"] = str(artifact_path) if artifact_path else None
    _write_json_atomic(result_path, result)
    command["status"] = result_status
    command["completed_at"] = result["timestamp"]
    command["result_path"] = str(result_path)
    commands.pop(command_id, None)
    completed = pending.setdefault("completed", {})
    if isinstance(completed, dict):
        completed[command_id] = command
    _write_json_atomic(pending_path, pending)
    return artifact_path


def wait_dom_command_result(command_path: Path, command_id: str, timeout_seconds: float) -> dict[str, Any] | None:
    deadline = time.monotonic() + timeout_seconds
    result_path = result_path_for(command_path, command_id)
    while time.monotonic() < deadline:
        if result_path.exists():
            try:
                return _read_json(result_path)
            except (OSError, json.JSONDecodeError):
                return None
        time.sleep(0.05)
    return None


def dom_command_status(command_path: Path, command_id: str) -> dict[str, Any]:
    pending_path = pending_path_for(command_path)
    if pending_path.exists():
        try:
            pending = _read_json(pending_path)
        except (OSError, json.JSONDecodeError):
            pending = {}
        commands = pending.get("commands")
        if isinstance(commands, dict) and command_id in commands:
            return {"found": True, **commands[command_id]}
        completed = pending.get("completed")
        if isinstance(completed, dict) and command_id in completed:
            return {"found": True, **completed[command_id]}
    result_path = result_path_for(command_path, command_id)
    if result_path.exists():
        try:
            return {"found": True, **_read_json(result_path)}
        except (OSError, json.JSONDecodeError):
            pass
    return {"found": False, "command_id": command_id}


def _json_response(
    handler: BaseHTTPRequestHandler,
    status: int,
    payload: dict[str, Any],
    *,
    allow_bridge_header: bool = False,
) -> None:
    body = json.dumps(payload).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Access-Control-Allow-Origin", "*")
    handler.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
    allowed_headers = "Content-Type, X-Screen-Agent-Bridge" if allow_bridge_header else "Content-Type"
    handler.send_header("Access-Control-Allow-Headers", allowed_headers)
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def make_handler(config: DomBridgeConfig) -> type[BaseHTTPRequestHandler]:
    class DomBridgeHandler(BaseHTTPRequestHandler):
        def _authorized(self) -> bool:
            return self.headers.get(BRIDGE_HEADER) == BRIDGE_HEADER_VALUE

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            return

        def do_OPTIONS(self) -> None:
            _json_response(
                self,
                204,
                {},
                allow_bridge_header=config.allow_unsafe_test_clients,
            )

        def do_POST(self) -> None:
            if not self._authorized():
                _json_response(self, 403, {"ok": False, "error": "unauthorized bridge client"})
                return
            if self.path not in {"/report", "/command-result"}:
                _json_response(self, 404, {"ok": False, "error": "not found"})
                return
            length = int(self.headers.get("Content-Length", "0"))
            if length > MAX_POST_BYTES:
                _json_response(self, 413, {"ok": False, "error": "payload too large"})
                return
            raw = self.rfile.read(length)
            try:
                payload = json.loads(raw.decode("utf-8"))
            except json.JSONDecodeError:
                _json_response(self, 400, {"ok": False, "error": "invalid json"})
                return
            if self.path == "/command-result":
                try:
                    artifact_path = record_dom_command_result(config, payload)
                except (OSError, ValueError, json.JSONDecodeError) as exc:
                    _json_response(self, 500, {"ok": False, "error": str(exc)})
                    return
                _json_response(
                    self,
                    200,
                    {
                        "ok": True,
                        "artifact_path": str(artifact_path) if artifact_path else None,
                    },
                )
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
            if parsed.path == "/health":
                _json_response(
                    self,
                    200,
                    {
                        "ok": True,
                        "service": "screen-agent-dom-bridge",
                        "command_path": str(config.command_path),
                        "registry_path": str(config.registry_path),
                    },
                )
                return
            if not self._authorized():
                _json_response(self, 403, {"ok": False, "error": "unauthorized bridge client"})
                return
            if parsed.path == "/command-status":
                query = parse_qs(parsed.query)
                command_id = (query.get("id") or [""])[0]
                if not command_id:
                    _json_response(self, 400, {"ok": False, "error": "missing id"})
                    return
                _json_response(self, 200, dom_command_status(config.command_path, command_id))
                return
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
                legacy_match = (
                    not requester["url"]
                    and not requester["title"]
                    and _legacy_queryless_request_matches(
                        config,
                        payload,
                    )
                )
                if not matches_requester and not legacy_match:
                    _json_response(self, 200, {"action": "none"})
                    return
                command_id = payload.get("command_id")
                if isinstance(command_id, str) and command_id:
                    pending_path = pending_path_for(config.command_path)
                    if pending_path.exists():
                        pending = _read_json(pending_path)
                        commands = pending.get("commands")
                        if isinstance(commands, dict) and isinstance(commands.get(command_id), dict):
                            commands[command_id]["status"] = "delivered"
                            commands[command_id]["delivered_at"] = now_iso()
                            _write_json_atomic(pending_path, pending)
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
