#!/usr/bin/env python3
"""Verify the DOM bridge fixture flow with an isolated Chrome profile.

This harness loads the repository's extension into an isolated Chrome for
Testing profile. It exercises the real service-worker proxy, content script,
bridge command polling, DOM click, result confirmation, and artifact path.
"""

from __future__ import annotations

import base64
import json
import os
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
CHROME_APP_NAME = "Google Chrome for Testing.app"


def wait_for_url(url: str, timeout: float = 10.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1):
                return
        except (OSError, urllib.error.URLError):
            time.sleep(0.1)
    raise RuntimeError(f"Timed out waiting for {url}")


def available_port() -> int:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return int(listener.getsockname()[1])


def find_test_chrome() -> Path:
    override = os.environ.get("SCREEN_AGENT_TEST_CHROME")
    if override:
        return Path(override).expanduser()
    cache = Path.home() / "Library/Caches/ms-playwright"
    candidates = sorted(
        cache.glob(
            f"chromium-*/chrome-mac-arm64/{CHROME_APP_NAME}/Contents/MacOS/"
            "Google Chrome for Testing"
        )
    )
    return candidates[-1] if candidates else Path("/missing/chrome-for-testing")


class CdpClient:
    def __init__(self, ws_url: str):
        parsed = urllib.parse.urlparse(ws_url)
        if parsed.hostname is None or parsed.port is None:
            raise RuntimeError(f"Invalid websocket URL: {ws_url}")
        self.socket = socket.create_connection((parsed.hostname, parsed.port), timeout=5)
        key = base64.b64encode(os.urandom(16)).decode()
        path = parsed.path + (f"?{parsed.query}" if parsed.query else "")
        request = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {parsed.hostname}:{parsed.port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.socket.sendall(request.encode())
        response = b""
        while b"\r\n\r\n" not in response:
            response += self.socket.recv(4096)
        if b" 101 " not in response.splitlines()[0]:
            raise RuntimeError(response.decode(errors="replace"))
        self.next_id = 1

    def close(self) -> None:
        self.socket.close()

    def call(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        message_id = self.next_id
        self.next_id += 1
        payload = json.dumps(
            {"id": message_id, "method": method, "params": params or {}}
        ).encode()
        header = bytearray([0x81])
        length = len(payload)
        if length < 126:
            header.append(0x80 | length)
        elif length < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", length))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", length))
        mask = os.urandom(4)
        header.extend(mask)
        self.socket.sendall(bytes(header) + bytes(byte ^ mask[i % 4] for i, byte in enumerate(payload)))
        while True:
            first, second = self.socket.recv(2)
            frame_length = second & 0x7F
            if frame_length == 126:
                frame_length = struct.unpack("!H", self.socket.recv(2))[0]
            elif frame_length == 127:
                frame_length = struct.unpack("!Q", self.socket.recv(8))[0]
            frame_mask = self.socket.recv(4) if second & 0x80 else b""
            frame = b""
            while len(frame) < frame_length:
                frame += self.socket.recv(frame_length - len(frame))
            if frame_mask:
                frame = bytes(byte ^ frame_mask[i % 4] for i, byte in enumerate(frame))
            try:
                parsed = json.loads(frame.decode())
            except json.JSONDecodeError:
                continue
            if parsed.get("id") == message_id:
                return parsed


def selected_fixture_target(debug_port: int) -> dict[str, Any]:
    targets = json.loads(
        urllib.request.urlopen(f"http://127.0.0.1:{debug_port}/json/list").read()
    )
    for target in targets:
        if target.get("type") == "page" and "safe-click-fixture.html" in target.get("url", ""):
            return target
    raise RuntimeError("Fixture page was not found in Chrome DevTools targets.")


def cdp_value(result: dict[str, Any]) -> Any:
    if "exceptionDetails" in result:
        raise RuntimeError(json.dumps(result["exceptionDetails"], indent=2))
    return result.get("result", {}).get("result", {}).get("value")


def run_command(command: list[str], *, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        command,
        cwd=ROOT,
        env=env,
        text=True,
        capture_output=True,
        timeout=15,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"Command failed ({result.returncode}): {' '.join(command)}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result


def parse_json_objects(text: str) -> list[dict[str, Any]]:
    decoder = json.JSONDecoder()
    index = 0
    objects: list[dict[str, Any]] = []
    while index < len(text):
        while index < len(text) and text[index].isspace():
            index += 1
        if index >= len(text):
            break
        value, index = decoder.raw_decode(text, index)
        if isinstance(value, dict):
            objects.append(value)
    return objects


def main() -> int:
    chrome_binary = find_test_chrome()
    if not chrome_binary.exists():
        print(
            "Chrome for Testing was not found in the Playwright cache; "
            "set SCREEN_AGENT_TEST_CHROME to its executable path",
            file=sys.stderr,
        )
        return 2

    bridge_port = available_port()
    fixture_port = available_port()
    debug_port = available_port()
    runtime_dir = Path(tempfile.mkdtemp(prefix="screen-agent-dom-fixture-"))
    profile_dir = runtime_dir / "chrome-profile"
    extension_dir = runtime_dir / "screen-agent-extension"
    shutil.copytree(ROOT / "extension/chrome-extension", extension_dir)
    worker_path = extension_dir / "service_worker.js"
    worker_path.write_text(
        worker_path.read_text(encoding="utf-8").replace(
            'const BRIDGE_ORIGIN = "http://127.0.0.1:8765";',
            f'const BRIDGE_ORIGIN = "http://127.0.0.1:{bridge_port}";',
            1,
        ),
        encoding="utf-8",
    )
    env = {
        **os.environ,
        "SCREEN_AGENT_DOM_STATE_PATH": str(runtime_dir / "dom" / "latest.json"),
        "SCREEN_AGENT_DOM_REGISTRY_PATH": str(runtime_dir / "dom" / "tabs.json"),
        "SCREEN_AGENT_TRACE_PATH": str(runtime_dir / "traces.jsonl"),
    }
    bridge = subprocess.Popen(
        [
            str(ROOT / ".venv/bin/screen-agent"),
            "bridge",
            "serve-dom",
            "--port",
            str(bridge_port),
            "--allow-unsafe-test-clients",
        ],
        cwd=ROOT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    fixture_server = subprocess.Popen(
        [sys.executable, "-m", "http.server", str(fixture_port), "--bind", "127.0.0.1"],
        cwd=ROOT / "fixtures",
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    chrome = subprocess.Popen(
        [
            str(chrome_binary),
            f"--user-data-dir={profile_dir}",
            f"--remote-debugging-port={debug_port}",
            f"--load-extension={extension_dir}",
            f"--disable-extensions-except={extension_dir}",
            "--use-mock-keychain",
            "--no-first-run",
            "--no-default-browser-check",
            "--new-window",
            f"http://127.0.0.1:{fixture_port}/safe-click-fixture.html",
        ],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        wait_for_url(f"http://127.0.0.1:{bridge_port}/health")
        wait_for_url(f"http://127.0.0.1:{fixture_port}/safe-click-fixture.html")
        wait_for_url(f"http://127.0.0.1:{debug_port}/json/version")

        target = selected_fixture_target(debug_port)
        cdp = CdpClient(target["webSocketDebuggerUrl"])
        try:
            cdp.call("Runtime.enable")
            for _ in range(50):
                ready = cdp_value(
                    cdp.call(
                        "Runtime.evaluate",
                        {
                            "expression": "({href: location.href, ready: document.readyState})",
                            "returnByValue": True,
                        },
                    )
                )
                if ready and "safe-click-fixture.html" in ready["href"] and ready["ready"] == "complete":
                    break
                time.sleep(0.1)
            else:
                raise RuntimeError(f"Fixture page was not ready: {ready!r}")
        finally:
            cdp.close()

        deadline = time.time() + 5
        while time.time() < deadline:
            inspect = run_command(
                [
                    str(ROOT / ".venv/bin/screen-agent"),
                    "inspect",
                    "--backend",
                    "dom",
                    "--target-url",
                    f"127.0.0.1:{fixture_port}",
                    "--target-title",
                    "screen-agent Safe Click Fixture",
                    "--limit",
                    "1",
                ],
                env=env,
            )
            if '"candidate_count": 10' in inspect.stdout:
                break
            time.sleep(0.2)
        else:
            raise RuntimeError("Loaded extension did not report fixture DOM candidates.")

        click = run_command(
            [
                str(ROOT / ".venv/bin/screen-agent"),
                "click",
                "click the test button",
                "--backend",
                "dom",
                "--target-url",
                f"127.0.0.1:{fixture_port}",
                "--target-title",
                "screen-agent Safe Click Fixture",
                "--approve",
                "--keep-artifact",
                "--artifact-detail",
                "debug",
            ],
            env=env,
        )
        result = parse_json_objects(click.stdout)[-1]["result"]
        if not result.get("executed"):
            raise RuntimeError(click.stdout)
        artifact_path = result["after"].get("artifact_path")
        if not artifact_path:
            raise RuntimeError("Click did not return an artifact path.")
        artifact = json.loads((ROOT / artifact_path).read_text(encoding="utf-8"))
        if artifact.get("result_status") != "clicked" or artifact.get("schema_version") != 1:
            raise RuntimeError(f"Unexpected artifact: {artifact}")

        cdp = CdpClient(selected_fixture_target(debug_port)["webSocketDebuggerUrl"])
        try:
            page_result = cdp.call(
                "Runtime.evaluate",
                {"expression": "document.querySelector('#result').textContent", "returnByValue": True},
            )
        finally:
            cdp.close()
        text = page_result["result"]["result"]["value"]
        if text != "Clicked Test Button":
            raise RuntimeError(f"Fixture output did not update: {text!r}")

        print(
            json.dumps(
                {
                    "ok": True,
                    "clicked": True,
                    "artifact_path": artifact_path,
                    "fixture_result": text,
                },
                indent=2,
            )
        )
        return 0
    finally:
        for process in (chrome, fixture_server, bridge):
            if process.poll() is None:
                process.send_signal(signal.SIGINT)
        for process in (chrome, fixture_server, bridge):
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
        shutil.rmtree(runtime_dir, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
