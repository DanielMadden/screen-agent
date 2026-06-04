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

V2 adds tiered control backends:

1. `dom`: explicit Chrome extension bridge for page candidates and approved DOM
   clicks.
2. `accessibility`: macOS Accessibility inspection and best-effort control.
3. `window-vision`: active-window screenshot, OCR, and optional Ollama vision.
4. `cursor`: physical cursor fallback behind an explicit control lease.

## Quickstart

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
screen-agent status
```

Useful commands:

```bash
screen-agent windows --all --app "Google Chrome"
screen-agent capture --active-window --dry-run
screen-agent capture --window-id 123 --dry-run
screen-agent inspect --backend accessibility --dry-run
screen-agent inspect --backend dom --target-title "Safe Click Fixture" --dry-run
screen-agent propose "click the test button" --backend window-vision
screen-agent propose "click search" --backend dom --target-title "Safe Click Fixture"
screen-agent click "click the test button" --backend cursor --lease --approve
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
  Vision reasoning uses `qwen2.5vl:latest` when `--provider ollama-vision` is
  selected.
- `openai`: adapter status is present but screenshot reasoning is opt-in only.
  Set `SCREEN_AGENT_ALLOW_OPENAI_SCREENSHOTS=true` and `OPENAI_API_KEY` before
  enabling it.

## Chrome Extension Bridge

The browser bridge is explicit and permission-based. It is not a stealth or
anti-detection layer.

1. Run `screen-agent bridge serve-dom`.
2. Open `chrome://extensions`.
3. Enable Developer Mode.
4. Load unpacked extension from `extension/chrome-extension`.
5. Run `screen-agent inspect --backend dom --dry-run`.

The extension reports visible interactive element metadata to localhost. Runtime
state is written under `.screen-agent/`, which is ignored by git. After changing
files under `extension/chrome-extension`, reload the unpacked extension in
`chrome://extensions` so existing tabs use the latest content script.

The DOM bridge keeps a local registry of reported tabs. Use `--target-url` or
`--target-title` to inspect/propose/click against a specific reported tab instead
of whichever page reported most recently:

```bash
screen-agent inspect --backend dom --target-title "Safe Click Fixture"
screen-agent click "click settings" --backend dom --target-title "Safe Click Fixture" --approve
```

For macOS windows, use `screen-agent windows --all` to find a `window_id`, then
pass it to capture/propose/click paths that use screenshot, OCR, vision, or
accessibility signals. macOS can capture many windows by id, including some that
are not frontmost, but minimized, protected, or non-renderable windows may still
be unavailable.

## Safety Model

The project defaults to one-action-at-a-time operation with explicit
confirmation gates before desktop UI actions. Physical cursor control requires a
modal lease when `--lease` is used, and returns control with a notification. It
must not copy secrets, raw browser profile data, auth tokens, passwords, private
keys, screenshots with sensitive content, or other sensitive material into logs
or git.

See [`docs/safety.md`](docs/safety.md) before adding real screen control.
