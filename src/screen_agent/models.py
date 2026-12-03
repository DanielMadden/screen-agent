"""Core data models for observations, targets, proposals, and results."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

TargetSource = Literal["accessibility", "ocr", "vision", "dom", "manual"]
ActionType = Literal[
    "click",
    "type",
    "select",
    "scroll",
    "press",
    "navigate",
    "submit",
    "wait",
    "none",
]
RiskLevel = Literal["safe", "confirm", "blocked"]
BackendName = Literal["auto", "dom", "accessibility", "window-vision", "cursor"]
CaptureMode = Literal["screen", "active-window", "window"]


def now_iso() -> str:
    """Return an ISO timestamp suitable for sanitized trace entries."""
    return datetime.now(UTC).isoformat()


@dataclass(frozen=True)
class Bounds:
    x: int
    y: int
    width: int
    height: int

    @property
    def center(self) -> tuple[int, int]:
        return (self.x + self.width // 2, self.y + self.height // 2)

    def clamp_positive(self) -> "Bounds":
        return Bounds(
            x=max(0, int(self.x)),
            y=max(0, int(self.y)),
            width=max(1, int(self.width)),
            height=max(1, int(self.height)),
        )


@dataclass(frozen=True)
class TargetCandidate:
    label: str
    source: TargetSource
    bounds: Bounds
    confidence: float
    role: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def normalized(self) -> "TargetCandidate":
        return TargetCandidate(
            label=self.label.strip(),
            source=self.source,
            bounds=self.bounds.clamp_positive(),
            confidence=max(0.0, min(1.0, float(self.confidence))),
            role=self.role,
            metadata=dict(self.metadata),
        )


@dataclass(frozen=True)
class Observation:
    timestamp: str
    active_app: str | None
    screen_size: tuple[int, int] | None
    candidates: list[TargetCandidate]
    screenshot_path: str | None = None
    capture_mode: CaptureMode = "screen"
    active_window: dict[str, Any] | None = None
    notes: list[str] = field(default_factory=list)

    def summary(self) -> dict[str, Any]:
        return {
            "timestamp": self.timestamp,
            "active_app": self.active_app,
            "screen_size": self.screen_size,
            "candidate_count": len(self.candidates),
            "capture_mode": self.capture_mode,
            "active_window": self.active_window,
            "notes": self.notes,
            "has_screenshot": self.screenshot_path is not None,
        }


@dataclass(frozen=True)
class ActionProposal:
    action_type: ActionType
    instruction: str
    target: TargetCandidate | None
    coordinates: tuple[int, int] | None
    confidence: float
    reason: str
    risk_level: RiskLevel
    provider: str
    backend: BackendName = "cursor"
    approval_required: bool = True

    def to_public_dict(self) -> dict[str, Any]:
        data = asdict(self)
        if self.target:
            data["target"] = {
                "label": self.target.label,
                "source": self.target.source,
                "bounds": asdict(self.target.bounds),
                "confidence": self.target.confidence,
                "role": self.target.role,
            }
        return data


@dataclass(frozen=True)
class ActionResult:
    executed: bool
    proposal: ActionProposal
    before: dict[str, Any]
    after: dict[str, Any] | None
    error: str | None = None

    def to_public_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ControlLease:
    lease_id: str
    backend: BackendName
    instruction: str
    requested_action: ActionProposal
    started_at: str
    active_app: str | None
    active_window: dict[str, Any] | None
    approved: bool = False
    ended_at: str | None = None
    takeover_reason: str | None = None


@dataclass(frozen=True)
class PausedFlowState:
    instruction: str
    observation_summary: dict[str, Any]
    proposal: dict[str, Any]
    backend: BackendName
    pause_reason: str
    timestamp: str
