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

## V2 Implementation

- Use backend priority `dom -> accessibility -> window-vision -> cursor`.
- Add active-window capture through Quartz window IDs where macOS permits it.
- Add recursive Accessibility inspection and best-effort named-target clicking.
- Add an explicit Chrome extension bridge through localhost, with no DevTools or
  stealth behavior.
- Add cursor leases with modal approval, returned-control notification, and
  last-step pause state when user takeover is inferred.
- Add Ollama vision support for `qwen2.5vl:latest` behind
  `--provider ollama-vision`.

## Next Implementation Path

- Harden DOM click artifacts and replay planning using
  [`docs/dom-artifacts-roadmap.md`](dom-artifacts-roadmap.md).
- Add an MCP server wrapper after the CLI behavior is reliable.
- Add replay only after trace review and explicit workflow approval.

## Design Constraints

- Prefer APIs or accessibility metadata when available; use raw coordinates only when needed.
- Execute one UI action per observation cycle.
- Avoid storing screenshots by default.
- Keep sensitive data out of logs and git.
- Include a fast kill switch before enabling live control.
