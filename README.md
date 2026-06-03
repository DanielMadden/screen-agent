# screen-agent

`screen-agent` is a Mac-first prototype for a screenshot-driven desktop control
agent. The intended loop is:

1. Observe the visible screen.
2. Reason about the current UI state.
3. Choose one small action.
4. Execute that action.
5. Observe again before continuing.

V1 is CLI-first and intentionally constrained: it can inspect the current screen,
propose one click target, and execute exactly one click only when `--approve` is
provided. It does not run autonomous loops.

## Quickstart

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
screen-agent status
```

Useful commands:

```bash
screen-agent capture --active-window --dry-run
screen-agent inspect --dry-run
screen-agent propose "click the test button"
screen-agent click "click the test button" --approve
```

Screenshots are temporary by default and are deleted unless `--keep-artifact` is
used.

For approved-click testing, open
[`fixtures/safe-click-fixture.html`](fixtures/safe-click-fixture.html) in a
browser and target `Test Button`. Do not use live workplace or account systems
for first-run validation.

## Provider Model

- `local`: default provider using macOS accessibility signals, OCR, and
  heuristic matching.
- `ollama`: local model status detection through `http://127.0.0.1:11434`.
  Vision reasoning is reported as unavailable until a model such as
  `qwen2.5vl` is installed.
- `openai`: adapter status is present but screenshot reasoning is opt-in only.
  Set `SCREEN_AGENT_ALLOW_OPENAI_SCREENSHOTS=true` and `OPENAI_API_KEY` before
  enabling it.

## Safety Model

The project defaults to one-action-at-a-time operation with explicit confirmation
gates before desktop UI actions. It must not copy secrets, raw browser profile
data, auth tokens, passwords, private keys, screenshots with sensitive content,
or other sensitive material into logs or git.

See [`docs/safety.md`](docs/safety.md) before adding real screen control.
