"""Sanitized workflow trace logging."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from screen_agent.models import ActionProposal, ActionResult, now_iso


def proposal_trace(proposal: ActionProposal, *, approved: bool | None = None) -> dict[str, Any]:
    target = proposal.target
    return {
        "timestamp": now_iso(),
        "instruction": proposal.instruction,
        "action_type": proposal.action_type,
        "provider": proposal.provider,
        "backend": proposal.backend,
        "confidence": round(proposal.confidence, 4),
        "risk_level": proposal.risk_level,
        "approved": approved,
        "target": None
        if target is None
        else {
            "source": target.source,
            "role": target.role,
            "confidence": round(target.confidence, 4),
            "bounds": {
                "x": target.bounds.x,
                "y": target.bounds.y,
                "width": target.bounds.width,
                "height": target.bounds.height,
            },
        },
    }


def result_trace(result: ActionResult) -> dict[str, Any]:
    trace = proposal_trace(result.proposal, approved=result.executed)
    trace.update({"executed": result.executed, "error": result.error})
    return trace


def append_trace(path: Path, entry: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, sort_keys=True) + "\n")
