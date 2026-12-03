"""Command line interface for screen-agent."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path
from urllib.parse import urlparse

from screen_agent.artifacts import clean_artifacts, export_artifacts, list_artifacts, read_artifact
from screen_agent.benchmark import run_replay_benchmark
from screen_agent.backends import execute_with_backend, normalize_backend, propose_auto
from screen_agent.capture import capture_screen, cleanup_capture, list_windows
from screen_agent.config import load_settings
from screen_agent.dom_bridge import (
    DomBridgeConfig,
    cancel_dom_command,
    serve_dom_bridge,
    wait_dom_command_result,
    write_dom_command,
)
from screen_agent.logging import append_trace, proposal_trace, result_trace
from screen_agent.observation import observe
from screen_agent.providers import provider_statuses
from screen_agent.replay import plan_dom_replay


def print_json(payload: object) -> None:
    print(json.dumps(payload, indent=2, sort_keys=True))


def cmd_status(_: argparse.Namespace) -> int:
    settings = load_settings()
    print_json(
        {
            "project": "screen-agent",
            "safety": {
                "mode": "tiered-approved-actions",
                "backend": settings.backend,
                "min_confidence": settings.min_confidence,
                "screenshots_saved_by_default": False,
                "cursor_lease_takeover_pixels": settings.lease_takeover_pixels,
                "cursor_lease_takeover_seconds": settings.lease_takeover_seconds,
                "dom_registry_max_age_seconds": settings.dom_registry_max_age_seconds,
            },
            "providers": [asdict(status) for status in provider_statuses(settings)],
        }
    )
    return 0


def cmd_capture(args: argparse.Namespace) -> int:
    mode = "active-window" if args.active_window else "screen"
    capture = capture_screen(keep_artifact=args.keep_artifact, mode=mode, window_id=args.window_id)
    payload = {
        "active_app": capture.active_app,
        "screen_size": capture.screen_size,
        "capture_mode": capture.capture_mode,
        "active_window": capture.active_window,
        "screenshot_path": str(capture.screenshot_path) if args.keep_artifact and capture.screenshot_path else None,
        "dry_run": args.dry_run,
        "notes": capture.notes,
    }
    print_json(payload)
    cleanup_capture(capture.screenshot_path, keep_artifact=args.keep_artifact)
    return 0


def cmd_windows(args: argparse.Namespace) -> int:
    windows, notes = list_windows(on_screen_only=not args.all)
    if args.app:
        windows = [window for window in windows if args.app.lower() in window.owner_name.lower()]
    print_json(
        {
            "windows": [
                {
                    "window_id": window.window_id,
                    "owner_name": window.owner_name,
                    "title": window.title,
                    "bounds": asdict(window.bounds),
                    "pid": window.pid,
                }
                for window in windows
            ],
            "notes": notes,
        }
    )
    return 0


def cmd_inspect(args: argparse.Namespace) -> int:
    settings = load_settings()
    backend = normalize_backend(args.backend or settings.backend)
    if backend in {"auto", "cursor"}:
        observation = observe(
            keep_artifact=args.keep_artifact,
            include_ocr=not args.no_ocr,
            window_id=args.window_id,
        )
    elif backend == "window-vision":
        observation = observe(
            keep_artifact=args.keep_artifact,
            include_ocr=not args.no_ocr,
            include_accessibility=False,
            capture_mode="active-window",
            window_id=args.window_id,
        )
    elif backend == "accessibility":
        observation = observe(
            keep_artifact=False,
            include_ocr=False,
            include_accessibility=True,
            capture_mode="screen",
            window_id=args.window_id,
        )
    else:
        observation, _proposal = propose_auto(
            "__inspect__",
            backend,
            settings,
            keep_artifact=args.keep_artifact,
            include_ocr=not args.no_ocr,
            window_id=args.window_id,
            target_url=args.target_url,
            target_title=args.target_title,
        )
    print_json(
        {
            "summary": observation.summary(),
            "candidates": [
                {
                    "label": candidate.label,
                    "source": candidate.source,
                    "role": candidate.role,
                    "bounds": asdict(candidate.bounds),
                    "confidence": candidate.confidence,
                }
                for candidate in observation.candidates[: args.limit]
            ],
        }
    )
    return 0


def cmd_propose(args: argparse.Namespace) -> int:
    settings = load_settings()
    if args.provider:
        settings = settings.__class__(**{**settings.__dict__, "provider": args.provider})
    backend = normalize_backend(args.backend or settings.backend)
    observation, proposal = propose_auto(
        args.instruction,
        backend,
        settings,
        keep_artifact=args.keep_artifact,
        include_ocr=not args.no_ocr,
        window_id=args.window_id,
        target_url=args.target_url,
        target_title=args.target_title,
    )
    append_trace(settings.trace_path, proposal_trace(proposal, approved=False))
    print_json(proposal.to_public_dict())
    return 0 if proposal.target is not None and proposal.risk_level != "blocked" else 2


def cmd_click(args: argparse.Namespace) -> int:
    settings = load_settings()
    if args.provider:
        settings = settings.__class__(**{**settings.__dict__, "provider": args.provider})
    if args.artifact_detail:
        settings = settings.__class__(
            **{**settings.__dict__, "dom_artifact_detail": args.artifact_detail}
        )
    backend = normalize_backend(args.backend or settings.backend)
    observation, proposal = propose_auto(
        args.instruction,
        backend,
        settings,
        keep_artifact=args.keep_artifact,
        include_ocr=not args.no_ocr,
        window_id=args.window_id,
        target_url=args.target_url,
        target_title=args.target_title,
    )
    print_json({"proposal": proposal.to_public_dict()})
    result = execute_with_backend(
        proposal,
        observation,
        approved=args.approve,
        settings=settings,
        lease=args.lease,
        target_url=args.target_url,
        target_title=args.target_title,
        keep_artifact=args.keep_artifact,
    )
    append_trace(settings.trace_path, result_trace(result))
    print_json({"result": result.to_public_dict()})
    return 0 if result.executed else 3


DOM_ACTIONS = {"click", "type", "select", "scroll", "press", "navigate", "submit"}
ALLOWED_KEYS = {
    "Enter",
    "Tab",
    "Escape",
    "ArrowUp",
    "ArrowDown",
    "ArrowLeft",
    "ArrowRight",
    "PageUp",
    "PageDown",
    "Home",
    "End",
    " ",
}


def cmd_act(args: argparse.Namespace) -> int:
    settings = load_settings()
    if args.value is not None and args.value_stdin:
        print_json({"executed": False, "error": "Use only one of --value or --value-stdin."})
        return 2
    value = sys.stdin.read() if args.value_stdin else args.value
    if not args.approve:
        print_json({"executed": False, "error": "Refusing DOM action without --approve."})
        return 3
    consequential = args.action == "submit" or (args.action == "press" and args.key == "Enter")
    if consequential and not args.approve_consequential:
        print_json(
            {
                "executed": False,
                "error": (
                    "Submission-capable actions require --approve-consequential immediately "
                    "before execution."
                ),
            }
        )
        return 3
    if args.action in {"type", "select"} and value is None:
        print_json({"executed": False, "error": f"{args.action} requires --value."})
        return 2
    if args.action == "type" and len(value) > 10_000:
        print_json({"executed": False, "error": "Typed value exceeds 10,000 characters."})
        return 2
    if args.action == "press" and args.key not in ALLOWED_KEYS:
        print_json({"executed": False, "error": "Key is not allowlisted."})
        return 2
    if args.action == "navigate":
        parsed = urlparse(args.destination_url or "")
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username:
            print_json({"executed": False, "error": "navigate requires a safe absolute HTTP(S) URL."})
            return 2
    if args.action == "scroll" and not 1 <= args.pixels <= 4000:
        print_json({"executed": False, "error": "scroll pixels must be between 1 and 4000."})
        return 2

    selector = None
    target = None
    metadata: dict[str, object] = {}
    selector_actions = {"click", "type", "select", "press", "submit"}
    if args.action in selector_actions:
        _observation, proposal = propose_auto(
            args.instruction,
            "dom",
            settings,
            target_url=args.target_url,
            target_title=args.target_title,
            # The typed action and the approval flags are the authorization
            # boundary. Here the free-text instruction is used only to resolve
            # a selector, so legacy risky-word classification must not erase it.
            enforce_instruction_safety=False,
        )
        if proposal.target is None or proposal.risk_level == "blocked":
            print_json({"executed": False, "error": "No matching DOM target."})
            return 2
        metadata = proposal.target.metadata
        selector = metadata.get("selector")
        if not isinstance(selector, str) or not selector:
            print_json({"executed": False, "error": "Resolved DOM target has no selector."})
            return 2
        if args.action == "type" and metadata.get("input_type") in {
            "password",
            "hidden",
            "file",
        }:
            print_json({"executed": False, "error": "Refusing to type into a sensitive field."})
            return 3
        target = {
            "label": proposal.target.label,
            "role": proposal.target.role,
            "selector": selector,
        }

    command_path = settings.dom_state_path.parent / "command.json"
    command_id = write_dom_command(
        command_path,
        selector,
        action=args.action,
        target_url=args.target_url or metadata.get("tab_url"),
        target_title=args.target_title or metadata.get("tab_title"),
        target=target,
        value=value,
        key=args.key if args.action == "press" else None,
        direction=args.direction if args.action == "scroll" else None,
        pixels=args.pixels if args.action == "scroll" else None,
        destination_url=args.destination_url if args.action == "navigate" else None,
        allow_consequential=args.approve_consequential,
    )
    result = wait_dom_command_result(
        command_path,
        command_id,
        settings.dom_result_timeout_seconds,
    )
    if result is None:
        cancel_dom_command(command_path, command_id)
        print_json({"executed": False, "command_id": command_id, "error": "DOM action timed out."})
        return 3
    print_json(
        {
            "executed": bool(result.get("executed", result.get("clicked"))),
            "command_id": command_id,
            "action": args.action,
            "result_status": result.get("result_status"),
            "error": result.get("error"),
        }
    )
    return 0 if result.get("executed", result.get("clicked")) else 3


def cmd_bridge(args: argparse.Namespace) -> int:
    settings = load_settings()
    default_domains = DomBridgeConfig().sensitive_domains
    configured_domains = settings.dom_sensitive_domains
    cli_domains = tuple(args.sensitive_domain or [])
    config = DomBridgeConfig(
        host=args.host,
        port=args.port,
        state_path=settings.dom_state_path,
        registry_path=settings.dom_registry_path,
        command_path=settings.dom_state_path.parent / "command.json",
        artifact_dir=settings.dom_state_path.parent.parent / "artifacts" / "dom-clicks",
        allow_unsafe_test_clients=args.allow_unsafe_test_clients,
        sensitive_domains=tuple(dict.fromkeys([*default_domains, *configured_domains, *cli_domains])),
    )
    serve_dom_bridge(config)
    return 0


def cmd_artifacts_list(args: argparse.Namespace) -> int:
    settings = load_settings()
    artifact_dir = settings.dom_state_path.parent.parent / "artifacts" / "dom-clicks"
    print_json({"artifacts": list_artifacts(artifact_dir, limit=args.limit)})
    return 0


def cmd_artifacts_show(args: argparse.Namespace) -> int:
    print_json(read_artifact(Path(args.path)))
    return 0


def cmd_artifacts_replay(args: argparse.Namespace) -> int:
    settings = load_settings()
    print_json(
        plan_dom_replay(
            Path(args.path),
            settings.dom_state_path,
            registry_path=settings.dom_registry_path,
            target_url=args.target_url,
            target_title=args.target_title,
        )
    )
    return 0


def cmd_artifacts_clean(args: argparse.Namespace) -> int:
    settings = load_settings()
    artifact_dir = settings.dom_state_path.parent.parent / "artifacts" / "dom-clicks"
    print_json(
        clean_artifacts(
            artifact_dir,
            older_than_days=args.older_than_days,
            approved=args.approve,
        )
    )
    return 0 if args.approve else 3


def cmd_artifacts_benchmark(args: argparse.Namespace) -> int:
    result = run_replay_benchmark(Path(args.path))
    print_json(result)
    return 0 if result["failed"] == 0 else 4


def cmd_artifacts_export(args: argparse.Namespace) -> int:
    settings = load_settings()
    artifact_dir = settings.dom_state_path.parent.parent / "artifacts" / "dom-clicks"
    print_json(
        export_artifacts(
            artifact_dir,
            Path(args.destination),
            approved=args.approve,
            limit=args.limit,
        )
    )
    return 0 if args.approve else 3


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="screen-agent")
    subcommands = parser.add_subparsers(dest="command", required=False)

    status = subcommands.add_parser("status", help="Show provider and safety status.")
    status.set_defaults(func=cmd_status)

    capture = subcommands.add_parser("capture", help="Capture screen metadata.")
    capture.add_argument("--active-window", action="store_true", help="Accepted for V1 compatibility.")
    capture.add_argument("--window-id", type=int, help="Capture a specific macOS window id.")
    capture.add_argument("--dry-run", action="store_true", help="Print metadata without taking action.")
    capture.add_argument("--keep-artifact", action="store_true", help="Keep screenshot artifact on disk.")
    capture.set_defaults(func=cmd_capture)

    windows = subcommands.add_parser("windows", help="List targetable macOS windows.")
    windows.add_argument("--all", action="store_true", help="Include off-screen/minimized windows when reported.")
    windows.add_argument("--app", help="Filter by app owner name.")
    windows.set_defaults(func=cmd_windows)

    inspect = subcommands.add_parser("inspect", help="Inspect visible target candidates.")
    inspect.add_argument("--dry-run", action="store_true", help="Accepted for V1 compatibility.")
    inspect.add_argument("--keep-artifact", action="store_true", help="Keep screenshot artifact on disk.")
    inspect.add_argument("--no-ocr", action="store_true", help="Skip OCR inspection.")
    inspect.add_argument("--backend", choices=["auto", "dom", "accessibility", "window-vision", "cursor"])
    inspect.add_argument("--window-id", type=int, help="Target a specific macOS window id.")
    inspect.add_argument("--target-url", help="Target a DOM tab/report whose URL contains this value.")
    inspect.add_argument("--target-title", help="Target a DOM tab/report whose title contains this value.")
    inspect.add_argument("--limit", type=int, default=40)
    inspect.set_defaults(func=cmd_inspect)

    propose = subcommands.add_parser("propose", help="Propose one click target.")
    propose.add_argument("instruction")
    propose.add_argument("--keep-artifact", action="store_true", help="Keep screenshot artifact on disk.")
    propose.add_argument("--no-ocr", action="store_true", help="Skip OCR inspection.")
    propose.add_argument("--backend", choices=["auto", "dom", "accessibility", "window-vision", "cursor"])
    propose.add_argument("--provider", choices=["local", "ollama-vision", "openai"])
    propose.add_argument("--window-id", type=int, help="Target a specific macOS window id.")
    propose.add_argument("--target-url", help="Target a DOM tab/report whose URL contains this value.")
    propose.add_argument("--target-title", help="Target a DOM tab/report whose title contains this value.")
    propose.set_defaults(func=cmd_propose)

    click = subcommands.add_parser("click", help="Execute one approved click.")
    click.add_argument("instruction")
    click.add_argument("--approve", action="store_true", help="Required to execute the click.")
    click.add_argument("--lease", action="store_true", help="Show a modal cursor-control lease for cursor fallback.")
    click.add_argument("--keep-artifact", action="store_true", help="Keep screenshot artifact on disk.")
    click.add_argument("--artifact-detail", choices=["minimal", "debug"], help="DOM artifact detail level.")
    click.add_argument("--no-ocr", action="store_true", help="Skip OCR inspection.")
    click.add_argument("--backend", choices=["auto", "dom", "accessibility", "window-vision", "cursor"])
    click.add_argument("--provider", choices=["local", "ollama-vision", "openai"])
    click.add_argument("--window-id", type=int, help="Target a specific macOS window id.")
    click.add_argument("--target-url", help="Target a DOM tab/report whose URL contains this value.")
    click.add_argument("--target-title", help="Target a DOM tab/report whose title contains this value.")
    click.set_defaults(func=cmd_click)

    act = subcommands.add_parser("act", help="Execute one approved typed DOM action.")
    act.add_argument("action", choices=sorted(DOM_ACTIONS))
    act.add_argument("instruction", help="Human-readable target instruction.")
    act.add_argument("--approve", action="store_true", help="Required for every live action.")
    act.add_argument(
        "--approve-consequential",
        action="store_true",
        help="Separately required immediately before form submission.",
    )
    act.add_argument("--value", help="Text or select option; never retained in result artifacts.")
    act.add_argument(
        "--value-stdin",
        action="store_true",
        help="Read the typed/select value from stdin so it is absent from process arguments.",
    )
    act.add_argument("--key", help="Allowlisted key for press.")
    act.add_argument("--direction", choices=["up", "down"], default="down")
    act.add_argument("--pixels", type=int, default=600)
    act.add_argument("--destination-url", help="Absolute HTTP(S) URL for navigate.")
    act.add_argument("--target-url", help="Current DOM tab URL selector.")
    act.add_argument("--target-title", help="Current DOM tab title selector.")
    act.set_defaults(func=cmd_act)

    bridge = subcommands.add_parser("bridge", help="Run local bridge services.")
    bridge_subcommands = bridge.add_subparsers(dest="bridge_command", required=True)
    bridge_serve = bridge_subcommands.add_parser("serve-dom", help="Serve the Chrome extension DOM bridge.")
    bridge_serve.add_argument("--host", default="127.0.0.1")
    bridge_serve.add_argument("--port", type=int, default=8765)
    bridge_serve.add_argument(
        "--allow-unsafe-test-clients",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    bridge_serve.add_argument(
        "--sensitive-domain",
        action="append",
        help="Suppress detailed DOM artifacts for this domain. Can be supplied more than once.",
    )
    bridge_serve.set_defaults(func=cmd_bridge)

    artifacts = subcommands.add_parser("artifacts", help="Inspect saved artifacts.")
    artifacts_subcommands = artifacts.add_subparsers(dest="artifacts_command", required=True)
    artifacts_list = artifacts_subcommands.add_parser("list", help="List saved artifacts.")
    artifacts_list.add_argument("--limit", type=int, default=20)
    artifacts_list.set_defaults(func=cmd_artifacts_list)
    artifacts_show = artifacts_subcommands.add_parser("show", help="Show one saved artifact.")
    artifacts_show.add_argument("path")
    artifacts_show.set_defaults(func=cmd_artifacts_show)
    artifacts_replay = artifacts_subcommands.add_parser(
        "replay",
        help="Plan a dry-run DOM replay from an artifact.",
    )
    artifacts_replay.add_argument("path")
    artifacts_replay.add_argument("--target-url", help="Target a DOM tab/report whose URL contains this value.")
    artifacts_replay.add_argument("--target-title", help="Target a DOM tab/report whose title contains this value.")
    artifacts_replay.set_defaults(func=cmd_artifacts_replay)
    artifacts_clean = artifacts_subcommands.add_parser(
        "clean",
        help="Delete old artifacts only when --approve is supplied.",
    )
    artifacts_clean.add_argument("--older-than-days", type=float, default=30)
    artifacts_clean.add_argument("--approve", action="store_true", help="Required to delete artifacts.")
    artifacts_clean.set_defaults(func=cmd_artifacts_clean)
    artifacts_benchmark = artifacts_subcommands.add_parser(
        "benchmark",
        help="Run fixture-driven replay locator benchmark scenarios.",
    )
    artifacts_benchmark.add_argument(
        "path",
        nargs="?",
        default="fixtures/replay-benchmark.json",
    )
    artifacts_benchmark.set_defaults(func=cmd_artifacts_benchmark)
    artifacts_export = artifacts_subcommands.add_parser(
        "export",
        help="Export artifacts only when --approve is supplied.",
    )
    artifacts_export.add_argument("destination")
    artifacts_export.add_argument("--limit", type=int)
    artifacts_export.add_argument("--approve", action="store_true", help="Required to export artifacts.")
    artifacts_export.set_defaults(func=cmd_artifacts_export)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not hasattr(args, "func"):
        args = parser.parse_args(["status"])
    return args.func(args)
