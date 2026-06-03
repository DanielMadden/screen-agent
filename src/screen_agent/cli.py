"""Command line interface for screen-agent V1."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from screen_agent.actions import execute_click
from screen_agent.capture import capture_screen, cleanup_capture
from screen_agent.config import load_settings
from screen_agent.logging import append_trace, proposal_trace, result_trace
from screen_agent.observation import observe
from screen_agent.planner import propose_click
from screen_agent.providers import provider_statuses


def print_json(payload: object) -> None:
    print(json.dumps(payload, indent=2, sort_keys=True))


def cmd_status(_: argparse.Namespace) -> int:
    settings = load_settings()
    print_json(
        {
            "project": "screen-agent",
            "safety": {
                "mode": "one-action-approved-clicks",
                "min_confidence": settings.min_confidence,
                "screenshots_saved_by_default": False,
            },
            "providers": [asdict(status) for status in provider_statuses(settings)],
        }
    )
    return 0


def cmd_capture(args: argparse.Namespace) -> int:
    capture = capture_screen(keep_artifact=args.keep_artifact)
    payload = {
        "active_app": capture.active_app,
        "screen_size": capture.screen_size,
        "screenshot_path": str(capture.screenshot_path) if args.keep_artifact and capture.screenshot_path else None,
        "dry_run": args.dry_run,
        "notes": capture.notes,
    }
    print_json(payload)
    cleanup_capture(capture.screenshot_path, keep_artifact=args.keep_artifact)
    return 0


def cmd_inspect(args: argparse.Namespace) -> int:
    observation = observe(keep_artifact=args.keep_artifact, include_ocr=not args.no_ocr)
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
    observation = observe(keep_artifact=args.keep_artifact, include_ocr=not args.no_ocr)
    proposal = propose_click(args.instruction, observation, provider=settings.provider)
    append_trace(settings.trace_path, proposal_trace(proposal, approved=False))
    print_json(proposal.to_public_dict())
    return 0 if proposal.target is not None and proposal.risk_level != "blocked" else 2


def cmd_click(args: argparse.Namespace) -> int:
    settings = load_settings()
    observation = observe(keep_artifact=args.keep_artifact, include_ocr=not args.no_ocr)
    proposal = propose_click(args.instruction, observation, provider=settings.provider)
    print_json({"proposal": proposal.to_public_dict()})
    result = execute_click(
        proposal,
        observation,
        approved=args.approve,
        min_confidence=settings.min_confidence,
    )
    append_trace(settings.trace_path, result_trace(result))
    print_json({"result": result.to_public_dict()})
    return 0 if result.executed else 3


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="screen-agent")
    subcommands = parser.add_subparsers(dest="command", required=False)

    status = subcommands.add_parser("status", help="Show provider and safety status.")
    status.set_defaults(func=cmd_status)

    capture = subcommands.add_parser("capture", help="Capture screen metadata.")
    capture.add_argument("--active-window", action="store_true", help="Accepted for V1 compatibility.")
    capture.add_argument("--dry-run", action="store_true", help="Print metadata without taking action.")
    capture.add_argument("--keep-artifact", action="store_true", help="Keep screenshot artifact on disk.")
    capture.set_defaults(func=cmd_capture)

    inspect = subcommands.add_parser("inspect", help="Inspect visible target candidates.")
    inspect.add_argument("--dry-run", action="store_true", help="Accepted for V1 compatibility.")
    inspect.add_argument("--keep-artifact", action="store_true", help="Keep screenshot artifact on disk.")
    inspect.add_argument("--no-ocr", action="store_true", help="Skip OCR inspection.")
    inspect.add_argument("--limit", type=int, default=40)
    inspect.set_defaults(func=cmd_inspect)

    propose = subcommands.add_parser("propose", help="Propose one click target.")
    propose.add_argument("instruction")
    propose.add_argument("--keep-artifact", action="store_true", help="Keep screenshot artifact on disk.")
    propose.add_argument("--no-ocr", action="store_true", help="Skip OCR inspection.")
    propose.set_defaults(func=cmd_propose)

    click = subcommands.add_parser("click", help="Execute one approved click.")
    click.add_argument("instruction")
    click.add_argument("--approve", action="store_true", help="Required to execute the click.")
    click.add_argument("--keep-artifact", action="store_true", help="Keep screenshot artifact on disk.")
    click.add_argument("--no-ocr", action="store_true", help="Skip OCR inspection.")
    click.set_defaults(func=cmd_click)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not hasattr(args, "func"):
        args = parser.parse_args(["status"])
    return args.func(args)
