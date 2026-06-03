"""Safety policy for one-action desktop control."""

from __future__ import annotations

from dataclasses import dataclass

from screen_agent.models import ActionProposal

RISKY_TERMS = {
    "submit",
    "send",
    "delete",
    "remove",
    "purchase",
    "buy",
    "pay",
    "install",
    "password",
    "vpn",
    "security",
    "oauth",
    "api key",
    "token",
    "upload",
    "captcha",
    "bypass",
    "confirm order",
    "transfer",
}


@dataclass(frozen=True)
class SafetyDecision:
    allowed: bool
    approval_required: bool
    risk_level: str
    reason: str


def classify_instruction(instruction: str) -> SafetyDecision:
    lower = instruction.lower()
    matched = sorted(term for term in RISKY_TERMS if term in lower)
    if matched:
        return SafetyDecision(
            allowed=False,
            approval_required=True,
            risk_level="blocked",
            reason=f"Blocked by safety policy due to risky term(s): {', '.join(matched)}",
        )
    return SafetyDecision(
        allowed=True,
        approval_required=True,
        risk_level="confirm",
        reason="Desktop actions require explicit approval.",
    )


def validate_click(proposal: ActionProposal, approved: bool, min_confidence: float) -> SafetyDecision:
    if proposal.risk_level == "blocked":
        return SafetyDecision(False, True, "blocked", proposal.reason)
    if proposal.action_type != "click":
        return SafetyDecision(False, True, "blocked", "V1 only executes click actions.")
    if not approved:
        return SafetyDecision(False, True, "confirm", "Refusing to click without --approve.")
    if proposal.confidence < min_confidence:
        return SafetyDecision(
            False,
            True,
            "confirm",
            f"Refusing low-confidence click: {proposal.confidence:.2f} < {min_confidence:.2f}.",
        )
    if proposal.coordinates is None:
        return SafetyDecision(False, True, "blocked", "No coordinates were proposed.")
    return SafetyDecision(True, True, "confirm", "Approved one-click action.")
