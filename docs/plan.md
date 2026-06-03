# screen-agent Architecture Plan

## Goal

Build a Mac-first desktop control agent that can use screenshots to understand visible UI context and execute one bounded action at a time.

## Intended Loop

1. **Observe**: capture the visible screen or active window.
2. **Describe state**: identify apps, windows, controls, and blockers.
3. **Decide**: choose the next single action needed to advance the user-approved task.
4. **Act**: click, type, scroll, drag, or press keys.
5. **Verify**: observe again and confirm the action had the expected effect.

## V1 Implementation

- `status` reports provider availability and safety defaults.
- `capture` uses macOS `screencapture` and deletes temporary screenshots unless
  explicitly told to keep an artifact.
- `inspect` normalizes accessibility and OCR detections into target candidates.
- `propose` chooses one click target using local heuristic matching.
- `click` executes one approved click and observes again afterward.
- Sanitized JSONL traces record action metadata without screenshots or raw OCR
  text.

## Next Implementation Path

- Add a safe local HTML fixture for manual click acceptance testing.
- Add an Ollama vision planner once a local vision model is installed.
- Add an MCP server wrapper after the CLI behavior is reliable.
- Add replay only after trace review and explicit workflow approval.

## Design Constraints

- Prefer APIs or accessibility metadata when available; use raw coordinates only when needed.
- Execute one UI action per observation cycle.
- Avoid storing screenshots by default.
- Keep sensitive data out of logs and git.
- Include a fast kill switch before enabling live control.
