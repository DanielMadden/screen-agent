"""Command line interface for screen-agent."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict

from screen_agent.backends import execute_with_backend, normalize_backend, propose_auto
from screen_agent.capture import capture_screen, cleanup_capture, list_windows
from screen_agent.config import load_settings
from screen_agent.dom_bridge import DomBridgeConfig, serve_dom_bridge
from screen_agent.logging import append_trace, proposal_trace, result_trace
from screen_agent.observation import observe
from screen_agent.providers import provider_statuses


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
    )
    append_trace(settings.trace_path, result_trace(result))
    print_json({"result": result.to_public_dict()})
    return 0 if result.executed else 3


def cmd_bridge(args: argparse.Namespace) -> int:
    config = DomBridgeConfig(host=args.host, port=args.port)
    serve_dom_bridge(config)
    return 0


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
    click.add_argument("--no-ocr", action="store_true", help="Skip OCR inspection.")
    click.add_argument("--backend", choices=["auto", "dom", "accessibility", "window-vision", "cursor"])
    click.add_argument("--provider", choices=["local", "ollama-vision", "openai"])
    click.add_argument("--window-id", type=int, help="Target a specific macOS window id.")
    click.add_argument("--target-url", help="Target a DOM tab/report whose URL contains this value.")
    click.add_argument("--target-title", help="Target a DOM tab/report whose title contains this value.")
    click.set_defaults(func=cmd_click)

    bridge = subcommands.add_parser("bridge", help="Run local bridge services.")
    bridge_subcommands = bridge.add_subparsers(dest="bridge_command", required=True)
    bridge_serve = bridge_subcommands.add_parser("serve-dom", help="Serve the Chrome extension DOM bridge.")
    bridge_serve.add_argument("--host", default="127.0.0.1")
    bridge_serve.add_argument("--port", type=int, default=8765)
    bridge_serve.set_defaults(func=cmd_bridge)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not hasattr(args, "func"):
        args = parser.parse_args(["status"])
    return args.func(args)
