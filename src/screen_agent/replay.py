"""Dry-run replay planning from saved artifacts."""

from __future__ import annotations

from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from screen_agent.artifacts import read_artifact
from screen_agent.dom_bridge import read_dom_candidates
from screen_agent.models import TargetCandidate


def _text_score(left: str | None, right: str | None) -> float:
    if not left or not right:
        return 0.0
    return SequenceMatcher(None, left.lower(), right.lower()).ratio()


def _locator_values(artifact: dict[str, Any]) -> dict[str, Any]:
    element = artifact.get("element") if isinstance(artifact.get("element"), dict) else {}
    locator_candidates = element.get("locatorCandidates")
    if not isinstance(locator_candidates, list):
        locator_candidates = []
    return {
        "selector": artifact.get("selector") or element.get("selector"),
        "label": element.get("label"),
        "role": element.get("role"),
        "test_id": element.get("testId"),
        "id": element.get("id"),
        "locator_candidates": locator_candidates,
    }


def _candidate_locator_values(candidate: TargetCandidate) -> dict[str, Any]:
    metadata = candidate.metadata
    return {
        "selector": metadata.get("selector"),
        "label": candidate.label,
        "role": candidate.role,
        "test_id": metadata.get("test_id"),
        "id": metadata.get("id"),
        "locator_candidates": metadata.get("locator_candidates") or [],
    }


def _locator_candidate_match(left: list[Any], right: list[Any]) -> float:
    best = 0.0
    for left_item in left:
        if not isinstance(left_item, dict):
            continue
        for right_item in right:
            if not isinstance(right_item, dict):
                continue
            strategy_matches = left_item.get("strategy") == right_item.get("strategy")
            value_matches = left_item.get("value") and left_item.get("value") == right_item.get("value")
            role_matches = left_item.get("role") and left_item.get("role") == right_item.get("role")
            name_matches = left_item.get("name") and _text_score(
                str(left_item.get("name")),
                str(right_item.get("name") or ""),
            )
            if strategy_matches and value_matches:
                best = max(best, 0.95)
            elif strategy_matches and role_matches and name_matches:
                best = max(best, 0.8 * float(name_matches))
    return best


def score_replay_candidate(artifact: dict[str, Any], candidate: TargetCandidate) -> float:
    locators = _locator_values(artifact)
    candidate_locators = _candidate_locator_values(candidate)
    score = 0.0
    if locators["test_id"] and candidate_locators["test_id"] == locators["test_id"]:
        score += 0.6
    if locators["id"] and candidate_locators["id"] == locators["id"]:
        score += 0.5
    if locators["selector"] and candidate_locators["selector"] == locators["selector"]:
        score += 0.65
    locator_score = _locator_candidate_match(
        locators["locator_candidates"],
        candidate_locators["locator_candidates"],
    )
    score += locator_score * 0.45
    if locators["role"] and candidate_locators["role"] == locators["role"]:
        score += 0.1
    if locators["label"]:
        score += _text_score(str(locators["label"]), candidate.label) * 0.25
    return min(1.0, score)


def plan_dom_replay(
    artifact_path: Path,
    state_path: Path,
    *,
    registry_path: Path | None = None,
    target_url: str | None = None,
    target_title: str | None = None,
) -> dict[str, Any]:
    artifact = read_artifact(artifact_path)
    candidates, notes = read_dom_candidates(
        state_path,
        registry_path=registry_path,
        target_url=target_url,
        target_title=target_title,
    )
    ranked = sorted(
        ((score_replay_candidate(artifact, candidate), candidate) for candidate in candidates),
        key=lambda item: item[0],
        reverse=True,
    )
    best_score, best = ranked[0] if ranked else (0.0, None)
    return {
        "dry_run": True,
        "source_artifact": str(artifact_path),
        "artifact_command_id": artifact.get("command_id"),
        "candidate_count": len(candidates),
        "notes": notes,
        "proposal": None
        if best is None
        else {
            "action": "click",
            "backend": "dom",
            "confidence": round(best_score, 4),
            "target": {
                "label": best.label,
                "role": best.role,
                "source": best.source,
                "selector": best.metadata.get("selector"),
                "bounds": {
                    "x": best.bounds.x,
                    "y": best.bounds.y,
                    "width": best.bounds.width,
                    "height": best.bounds.height,
                },
            },
        },
    }
