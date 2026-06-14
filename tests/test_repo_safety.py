from pathlib import Path


def test_screen_agent_runtime_directory_is_gitignored():
    gitignore = Path(".gitignore").read_text(encoding="utf-8")

    assert ".screen-agent/" in gitignore.splitlines()
