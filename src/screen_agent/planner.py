"""Local instruction-to-target planner."""

from __future__ import annotations

import re
from difflib import SequenceMatcher

from screen_agent.models import ActionProposal, Observation, TargetCandidate
from screen_agent.safety import classify_instruction

STOP_WORDS = {
    "a",
    "an",
    "and",
    "button",
    "click",
    "hit",
    "on",
    "press",
    "tap",
    "the",
    "to",
}

SOURCE_WEIGHT = {
    "accessibility": 0.2,
    "ocr": 0.05,
    "vision": 0.0,
    "manual": 0.0,
}


def tokenize(text: str) -> set[str]:
    return {word for word in re.findall(r"[a-z0-9]+", text.lower()) if word not in STOP_WORDS}


def score_candidate(instruction: str, candidate: TargetCandidate) -> float:
    instruction_tokens = tokenize(instruction)
    label_tokens = tokenize(candidate.label)
    if not instruction_tokens or not label_tokens:
        token_score = 0.0
    else:
        token_score = len(instruction_tokens & label_tokens) / len(instruction_tokens)
    fuzzy = SequenceMatcher(None, instruction.lower(), candidate.label.lower()).ratio()
    score = (token_score * 0.55) + (fuzzy * 0.25) + (candidate.confidence * 0.2)
    score += SOURCE_WEIGHT.get(candidate.source, 0.0)
    return max(0.0, min(1.0, score))


def propose_click(
    instruction: str,
    observation: Observation,
    provider: str = "local",
    *,
    enforce_instruction_safety: bool = True,
) -> ActionProposal:
    safety = classify_instruction(instruction) if enforce_instruction_safety else None
    if safety is not None and not safety.allowed:
        return ActionProposal(
            action_type="click",
            instruction=instruction,
            target=None,
            coordinates=None,
            confidence=0.0,
            reason=safety.reason,
            risk_level="blocked",
            provider=provider,
            approval_required=True,
        )

    ranked = sorted(
        ((score_candidate(instruction, candidate), candidate) for candidate in observation.candidates),
        key=lambda item: item[0],
        reverse=True,
    )
    if not ranked:
        return ActionProposal(
            action_type="click",
            instruction=instruction,
            target=None,
            coordinates=None,
            confidence=0.0,
            reason="No target candidates were detected.",
            risk_level="confirm",
            provider=provider,
            approval_required=True,
        )

    confidence, target = ranked[0]
    coordinates = target.bounds.center
    return ActionProposal(
        action_type="click",
        instruction=instruction,
        target=target,
        coordinates=coordinates,
        confidence=confidence,
        reason=f"Best match is {target.source} target '{target.label}'.",
        risk_level="confirm",
        provider=provider,
        approval_required=True,
    )
