from pathlib import Path

from screen_agent.benchmark import run_replay_benchmark


def test_run_replay_benchmark_fixture_passes():
    result = run_replay_benchmark(Path("fixtures/replay-benchmark.json"))

    assert result["scenario_count"] == 3
    assert result["failed"] == 0
    assert result["passed"] == 3
