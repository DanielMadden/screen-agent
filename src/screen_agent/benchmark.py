"""Fixture-driven replay robustness benchmarks."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from screen_agent.replay import plan_dom_replay


def run_replay_benchmark(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    scenarios = payload.get("scenarios") if isinstance(payload, dict) else []
    results: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="screen-agent-replay-benchmark-") as tmp:
        tmpdir = Path(tmp)
        for index, scenario in enumerate(scenarios):
            artifact_path = tmpdir / f"artifact-{index}.json"
            state_path = tmpdir / f"state-{index}.json"
            artifact_path.write_text(json.dumps(scenario.get("artifact", {})), encoding="utf-8")
            state_path.write_text(json.dumps(scenario.get("state", {})), encoding="utf-8")
            plan = plan_dom_replay(artifact_path, state_path)
            selector = None
            if plan.get("proposal"):
                selector = plan["proposal"]["target"]["selector"]
            expected = scenario.get("expected_selector")
            results.append(
                {
                    "name": scenario.get("name") or f"scenario-{index}",
                    "passed": selector == expected,
                    "expected_selector": expected,
                    "actual_selector": selector,
                    "confidence": plan.get("proposal", {}).get("confidence")
                    if plan.get("proposal")
                    else 0.0,
                }
            )
    passed = sum(1 for result in results if result["passed"])
    return {
        "scenario_count": len(results),
        "passed": passed,
        "failed": len(results) - passed,
        "results": results,
    }
