"""Artifact discovery helpers."""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path
from typing import Any


def list_artifacts(artifact_dir: Path, *, limit: int = 20) -> list[dict[str, Any]]:
    if not artifact_dir.exists():
        return []
    artifacts: list[dict[str, Any]] = []
    for path in sorted(artifact_dir.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        artifacts.append(
            {
                "path": str(path),
                "artifact_type": payload.get("artifact_type"),
                "schema_version": payload.get("schema_version"),
                "timestamp": payload.get("timestamp"),
                "backend": payload.get("backend"),
                "command_id": payload.get("command_id"),
                "result_status": payload.get("result_status"),
                "clicked": payload.get("clicked"),
                "selector": payload.get("selector"),
                "target_url": payload.get("target_url"),
                "target_title": payload.get("target_title"),
            }
        )
        if len(artifacts) >= limit:
            break
    return artifacts


def read_artifact(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def clean_artifacts(artifact_dir: Path, *, older_than_days: float, approved: bool) -> dict[str, Any]:
    if not artifact_dir.exists():
        return {"approved": approved, "deleted": [], "would_delete": []}
    cutoff = time.time() - (older_than_days * 24 * 60 * 60)
    candidates = [
        path
        for path in artifact_dir.glob("*.json")
        if path.is_file() and path.stat().st_mtime < cutoff
    ]
    if not approved:
        return {
            "approved": False,
            "deleted": [],
            "would_delete": [str(path) for path in candidates],
        }
    deleted: list[str] = []
    for path in candidates:
        path.unlink()
        deleted.append(str(path))
    return {"approved": True, "deleted": deleted, "would_delete": []}


def export_artifacts(
    artifact_dir: Path,
    destination: Path,
    *,
    approved: bool,
    limit: int | None = None,
) -> dict[str, Any]:
    if not artifact_dir.exists():
        return {"approved": approved, "exported": [], "would_export": []}
    artifacts = sorted(
        (path for path in artifact_dir.glob("*.json") if path.is_file()),
        key=lambda item: item.stat().st_mtime,
        reverse=True,
    )
    if limit is not None:
        artifacts = artifacts[: max(0, limit)]
    if not approved:
        return {
            "approved": False,
            "exported": [],
            "would_export": [str(path) for path in artifacts],
            "destination": str(destination),
        }
    destination.mkdir(parents=True, exist_ok=True)
    exported: list[str] = []
    for path in artifacts:
        target = destination / path.name
        shutil.copy2(path, target)
        exported.append(str(target))
    return {
        "approved": True,
        "exported": exported,
        "would_export": [],
        "destination": str(destination),
    }
