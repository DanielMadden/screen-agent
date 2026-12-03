import json
import threading
import urllib.error
import urllib.request
from datetime import UTC, datetime
from http.server import ThreadingHTTPServer
from pathlib import Path

from screen_agent.dom_bridge import (
    BRIDGE_HEADER,
    BRIDGE_HEADER_VALUE,
    cancel_dom_command,
    DomBridgeConfig,
    dom_command_status,
    make_handler,
    pending_path_for,
    read_dom_candidates,
    record_dom_command_result,
    result_path_for,
    wait_dom_command_result,
    write_dom_command,
)

ROOT = Path(__file__).resolve().parents[1]


def test_extension_routes_loopback_requests_through_service_worker():
    content = (ROOT / "extension/chrome-extension/content.js").read_text(encoding="utf-8")
    worker = (ROOT / "extension/chrome-extension/service_worker.js").read_text(
        encoding="utf-8"
    )

    assert "chrome.runtime.sendMessage" in content
    assert "fetch(`${BRIDGE_ORIGIN}" not in content
    assert "chrome.runtime.onMessage.addListener" in worker
    assert 'sender.id !== chrome.runtime.id' in worker
    assert '"X-Screen-Agent-Bridge": BRIDGE_HEADER_VALUE' in worker


def test_read_dom_candidates_from_state_file(tmp_path):
    state = tmp_path / "latest.json"
    state.write_text(
        json.dumps(
            {
                "title": "Fixture",
                "url": "https://example.test",
                "candidates": [
                    {
                        "label": "Test Button",
                        "selector": "#test-button",
                        "bounds": {"x": 1, "y": 2, "width": 3, "height": 4},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    candidates, notes = read_dom_candidates(state)

    assert notes == ["dom_page_title=Fixture"]
    assert candidates[0].label == "Test Button"
    assert candidates[0].metadata["selector"] == "#test-button"


def test_write_dom_command(tmp_path):
    command = tmp_path / "command.json"

    command_id = write_dom_command(command, "#test-button", target_url="fixture", target_title="Safe")

    payload = json.loads(command.read_text(encoding="utf-8"))
    assert payload["action"] == "click"
    assert payload["artifact_requested"] is False
    assert payload["command_id"] == command_id
    assert payload["selector"] == "#test-button"
    assert payload["target_title"] == "Safe"
    assert payload["target_url"] == "fixture"
    pending = json.loads(pending_path_for(command).read_text(encoding="utf-8"))
    assert command_id in pending["commands"]


def test_write_dom_command_can_request_artifact(tmp_path):
    command = tmp_path / "command.json"

    command_id = write_dom_command(
        command,
        "#test-button",
        target_url="fixture",
        target_title="Safe",
        keep_artifact=True,
        artifact_detail="debug",
        target={"label": "Test Button", "role": "button"},
    )

    payload = json.loads(command.read_text(encoding="utf-8"))
    assert command_id
    assert payload["action"] == "click"
    assert payload["artifact_requested"] is True
    assert payload["artifact_detail"] == "debug"
    assert payload["command_id"] == command_id
    assert payload["target"] == {"label": "Test Button", "role": "button"}


def test_type_value_is_only_in_ephemeral_command(tmp_path):
    command = tmp_path / "dom" / "command.json"
    command_id = write_dom_command(
        command,
        "#name",
        action="type",
        value="private typed value",
        target_url="https://example.test/form",
    )

    delivered = json.loads(command.read_text(encoding="utf-8"))
    pending_text = pending_path_for(command).read_text(encoding="utf-8")
    assert delivered["value"] == "private typed value"
    assert "private typed value" not in pending_text
    assert json.loads(pending_text)["commands"][command_id]["value_present"] is True
    assert command.stat().st_mode & 0o777 == 0o600


def test_cancel_dom_command_removes_typed_value(tmp_path):
    command = tmp_path / "dom" / "command.json"
    command_id = write_dom_command(command, "#name", action="type", value="private value")
    cancel_dom_command(command, command_id)
    assert not command.exists()
    pending_text = pending_path_for(command).read_text(encoding="utf-8")
    assert command_id not in json.loads(pending_text)["commands"]
    assert "private value" not in pending_text


def test_record_generic_dom_action_result_omits_typed_value(tmp_path):
    command = tmp_path / "dom" / "command.json"
    config = DomBridgeConfig(command_path=command)
    command_id = write_dom_command(command, "#name", action="type", value="do not retain")

    record_dom_command_result(
        config,
        {
            "action": "type",
            "command_id": command_id,
            "selector": "#name",
            "executed": True,
            "result_status": "typed",
        },
    )

    result_path = result_path_for(command, command_id)
    result_text = result_path.read_text(encoding="utf-8")
    pending_text = pending_path_for(command).read_text(encoding="utf-8")
    assert "do not retain" not in result_text
    assert "do not retain" not in pending_text
    result = json.loads(result_text)
    assert result["artifact_type"] == "dom-action-result"
    assert result["executed"] is True
    assert result["result_status"] == "typed"


def test_record_dom_command_result_writes_sanitized_artifact(tmp_path):
    command = tmp_path / "dom" / "command.json"
    config = DomBridgeConfig(
        command_path=command,
        artifact_dir=tmp_path / "artifacts",
    )
    command_id = write_dom_command(
        command,
        "#test-button",
        target_url="https://example.test/fixture?token=secret",
        target_title="Safe Fixture",
        keep_artifact=True,
        target={"label": "Test Button"},
    )

    artifact_path = record_dom_command_result(
        config,
        {
            "action": "click",
            "artifact_requested": True,
            "command_id": command_id,
            "selector": "#test-button",
            "target_url": "https://example.test/fixture?token=secret",
            "target_title": "Safe Fixture",
            "target": {"label": "Test Button"},
            "clicked": True,
            "element": {
                "label": "Test Button",
                "selector": "#test-button",
                "tag": "button",
                "role": "button",
                "bounds": {"x": 1, "y": 2, "width": 3, "height": 4},
            },
        },
    )

    assert artifact_path is not None
    payload = json.loads(artifact_path.read_text(encoding="utf-8"))
    assert payload["schema_version"] == 1
    assert payload["artifact_type"] == "dom-click-result"
    assert payload["backend"] == "dom"
    assert payload["command_id"] == command_id
    assert payload["target_url"] == "https://example.test/fixture"
    assert payload["clicked"] is True
    assert payload["element"]["selector"] == "#test-button"
    result = wait_dom_command_result(command, command_id, 0.1)
    assert result is not None
    assert result["result_status"] == "clicked"
    pending = json.loads(pending_path_for(command).read_text(encoding="utf-8"))
    assert command_id not in pending["commands"]
    assert command_id in pending["completed"]


def test_record_dom_command_result_rejects_unknown_command(tmp_path):
    config = DomBridgeConfig(command_path=tmp_path / "dom" / "command.json")

    try:
        record_dom_command_result(
            config,
            {
                "action": "click",
                "command_id": "not-pending",
                "selector": "#test-button",
                "clicked": True,
            },
        )
    except ValueError as exc:
        assert "pending" in str(exc)
    else:
        raise AssertionError("expected unknown command_id to be rejected")


def test_record_dom_command_result_writes_status_without_artifact(tmp_path):
    command = tmp_path / "dom" / "command.json"
    config = DomBridgeConfig(command_path=command)
    command_id = write_dom_command(command, "#test-button")

    artifact_path = record_dom_command_result(
        config,
        {
            "action": "click",
            "artifact_requested": False,
            "command_id": command_id,
            "selector": "#test-button",
            "clicked": True,
            "element": {"selector": "#test-button"},
        },
    )

    assert artifact_path is None
    result = json.loads(result_path_for(command, command_id).read_text(encoding="utf-8"))
    assert result["clicked"] is True
    assert result["artifact_path"] is None


def test_record_dom_command_result_caps_and_redacts_strings(tmp_path):
    command = tmp_path / "dom" / "command.json"
    config = DomBridgeConfig(command_path=command, artifact_dir=tmp_path / "artifacts")
    command_id = write_dom_command(
        command,
        "#test-button",
        target_url="https://example.test/path?api_key=secret",
        keep_artifact=True,
    )

    artifact_path = record_dom_command_result(
        config,
        {
            "action": "click",
            "command_id": command_id,
            "selector": "#test-button",
            "target_url": "https://example.test/path?api_key=secret",
            "target_title": "Token token=secret " + ("x" * 400),
            "clicked": True,
            "element": {"label": "Password password=secret " + ("x" * 400)},
        },
    )

    payload = json.loads(artifact_path.read_text(encoding="utf-8"))
    assert payload["target_url"] == "https://example.test/path"
    assert "secret" not in payload["target_title"]
    assert len(payload["target_title"]) <= 240
    assert "secret" not in payload["element"]["label"]
    assert len(payload["element"]["label"]) <= 240


def test_record_dom_command_result_suppresses_sensitive_domain_artifact(tmp_path):
    command = tmp_path / "dom" / "command.json"
    config = DomBridgeConfig(
        command_path=command,
        artifact_dir=tmp_path / "artifacts",
        sensitive_domains=("secret.test",),
    )
    command_id = write_dom_command(
        command,
        "#login",
        target_url="https://secret.test/login",
        keep_artifact=True,
    )

    artifact_path = record_dom_command_result(
        config,
        {
            "action": "click",
            "command_id": command_id,
            "selector": "#login",
            "target_url": "https://secret.test/login",
            "target_title": "Sensitive Account",
            "clicked": True,
            "element": {"label": "Sensitive Button"},
        },
    )

    assert artifact_path is None
    result = json.loads(result_path_for(command, command_id).read_text(encoding="utf-8"))
    assert result["clicked"] is True
    assert result["artifact_suppressed"] is True
    assert result["target_title"] == "[REDACTED]"
    assert result["element"] is None


def test_record_dom_command_result_rejects_duplicate_result(tmp_path):
    command = tmp_path / "dom" / "command.json"
    config = DomBridgeConfig(command_path=command)
    command_id = write_dom_command(command, "#test-button")
    payload = {
        "action": "click",
        "command_id": command_id,
        "selector": "#test-button",
        "clicked": True,
    }
    record_dom_command_result(config, payload)

    try:
        record_dom_command_result(config, payload)
    except ValueError as exc:
        assert "pending" in str(exc)
    else:
        raise AssertionError("expected duplicate command result to be rejected")


def test_dom_command_status_reads_completed_command(tmp_path):
    command = tmp_path / "dom" / "command.json"
    config = DomBridgeConfig(command_path=command)
    command_id = write_dom_command(command, "#test-button")
    record_dom_command_result(
        config,
        {
            "action": "click",
            "command_id": command_id,
            "selector": "#test-button",
            "clicked": True,
        },
    )

    status = dom_command_status(command, command_id)

    assert status["found"] is True
    assert status["status"] == "clicked"


def test_dom_bridge_http_command_flow(tmp_path):
    command = tmp_path / "dom" / "command.json"
    config = DomBridgeConfig(
        command_path=command,
        state_path=tmp_path / "dom" / "latest.json",
        registry_path=tmp_path / "dom" / "tabs.json",
        artifact_dir=tmp_path / "artifacts",
    )
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(config))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{server.server_port}"
    try:
        command_id = write_dom_command(
            command,
            "#test-button",
            target_url="fixture",
            target_title="Safe",
            keep_artifact=True,
            target={"label": "Test Button"},
        )
        command_request = urllib.request.Request(
            f"{base_url}/command?url=https://example.test/fixture&title=Safe%20Fixture",
            headers={BRIDGE_HEADER: BRIDGE_HEADER_VALUE},
        )
        with urllib.request.urlopen(command_request, timeout=2) as response:
            payload = json.loads(response.read().decode("utf-8"))
        assert payload["command_id"] == command_id

        request = urllib.request.Request(
            f"{base_url}/command-result",
            data=json.dumps(
                {
                    "action": "click",
                    "artifact_requested": True,
                    "command_id": command_id,
                    "selector": "#test-button",
                    "target_url": "https://example.test/fixture",
                    "target_title": "Safe Fixture",
                    "clicked": True,
                    "element": {"selector": "#test-button", "label": "Test Button"},
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json", BRIDGE_HEADER: BRIDGE_HEADER_VALUE},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=2) as response:
            result = json.loads(response.read().decode("utf-8"))
        assert result["ok"] is True
        assert result["artifact_path"]

        status_request = urllib.request.Request(
            f"{base_url}/command-status?id={command_id}",
            headers={BRIDGE_HEADER: BRIDGE_HEADER_VALUE},
        )
        with urllib.request.urlopen(status_request, timeout=2) as response:
            status = json.loads(response.read().decode("utf-8"))
        assert status["found"] is True
        assert status["status"] == "clicked"
    finally:
        server.shutdown()
        server.server_close()


def test_dom_bridge_rejects_ordinary_web_request(tmp_path):
    config = DomBridgeConfig(command_path=tmp_path / "dom" / "command.json")
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(config))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{server.server_port}/command", timeout=2)
        except urllib.error.HTTPError as exc:
            assert exc.code == 403
        else:
            raise AssertionError("bridge accepted an unauthenticated webpage request")
    finally:
        server.shutdown()
        server.server_close()


def test_absolute_target_url_rejects_lookalike_host(tmp_path):
    registry = tmp_path / "tabs.json"
    registry.write_text(
        json.dumps(
            {
                "tabs": {
                    "attacker": {
                        "title": "Attacker",
                        "url": "https://example.com.evil.test/path",
                        "timestamp": datetime.now(UTC).isoformat(),
                        "candidates": [],
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    candidates, notes = read_dom_candidates(
        tmp_path / "latest.json",
        registry_path=registry,
        target_url="https://example.com/path",
        max_age_seconds=30,
    )
    assert candidates == []
    assert "No fresh DOM tab matched" in notes[0]


def test_read_dom_candidates_from_registry_target(tmp_path):
    latest = tmp_path / "latest.json"
    registry = tmp_path / "tabs.json"
    registry.write_text(
        json.dumps(
            {
                "tabs": {
                    "one": {
                        "title": "Other",
                        "url": "https://example.test/other",
                        "timestamp": "2026-06-03T00:00:00Z",
                        "candidates": [
                            {
                                "label": "Other Button",
                                "selector": "#other",
                                "bounds": {"x": 1, "y": 2, "width": 3, "height": 4},
                            }
                        ],
                    },
                    "two": {
                        "title": "Safe Fixture",
                        "url": "https://example.test/fixture",
                        "timestamp": "2026-06-03T00:00:01Z",
                        "candidates": [
                            {
                                "label": "Target Button",
                                "selector": "#target",
                                "bounds": {"x": 5, "y": 6, "width": 7, "height": 8},
                            }
                        ],
                    },
                }
            }
        ),
        encoding="utf-8",
    )

    candidates, notes = read_dom_candidates(
        latest,
        registry_path=registry,
        target_url="fixture",
        target_title="Safe",
    )

    assert notes == ["dom_page_title=Safe Fixture"]
    assert candidates[0].label == "Target Button"


def test_read_dom_candidates_can_filter_stale_registry_entries(tmp_path):
    latest = tmp_path / "latest.json"
    registry = tmp_path / "tabs.json"
    registry.write_text(
        json.dumps(
            {
                "tabs": {
                    "old": {
                        "title": "Safe Fixture",
                        "url": "https://example.test/fixture",
                        "timestamp": "2020-01-01T00:00:00Z",
                        "candidates": [
                            {
                                "label": "Old Button",
                                "selector": "#old",
                                "bounds": {"x": 1, "y": 2, "width": 3, "height": 4},
                            }
                        ],
                    },
                    "fresh": {
                        "title": "Safe Fixture",
                        "url": "https://example.test/fixture",
                        "timestamp": datetime.now(UTC).isoformat(),
                        "candidates": [
                            {
                                "label": "Fresh Button",
                                "selector": "#fresh",
                                "bounds": {"x": 5, "y": 6, "width": 7, "height": 8},
                            }
                        ],
                    },
                }
            }
        ),
        encoding="utf-8",
    )

    candidates, notes = read_dom_candidates(
        latest,
        registry_path=registry,
        target_url="fixture",
        target_title="Safe",
        max_age_seconds=30,
    )

    assert notes == ["dom_page_title=Safe Fixture"]
    assert candidates[0].label == "Fresh Button"
