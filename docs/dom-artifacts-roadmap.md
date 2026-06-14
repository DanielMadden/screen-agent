# DOM Click Artifacts Roadmap

## Purpose

DOM click artifacts should make browser-extension actions easier to audit,
debug, and eventually replay without turning the extension into a broad page
state recorder. The artifact should answer a few bounded questions:

- What command did the CLI ask the extension to run?
- Which tab/page accepted the command?
- Which element matched?
- Was a click actually attempted?
- What locator evidence could help a later tool find the same element again?

Artifacts must stay opt-in and privacy-aware. They should not collect cookies,
browser profiles, local storage, password fields, input values, screenshots, or
raw page state.

## Immediate Improvements

1. Wait for extension confirmation before reporting success.

   `execute_dom()` currently reports success when the command is queued. It
   should wait briefly for a matching command result and only return
   `executed=true` when the extension confirms that it found the selector and
   attempted the click. If the result does not arrive within a short timeout,
   the CLI should report a queued-but-unconfirmed state.

2. Tie result artifacts to bridge-issued command IDs.

   `/command-result` should only persist artifacts for command IDs that the
   bridge created and still considers pending. Once a result is accepted, the
   pending ID should be consumed. This prevents arbitrary local POSTs from
   creating misleading artifacts.

3. Avoid losing the result when clicks navigate.

   Some clicks trigger immediate navigation or unload the content script before
   the post-click result reaches the bridge. Record a pre-click result before
   calling `element.click()`, then use `navigator.sendBeacon()` or a best-effort
   short timeout for post-click confirmation.

4. Store richer replay locators.

   A CSS selector alone is brittle. Save multiple locator strategies so future
   tools can choose the safest match:

   - CSS selector,
   - element `id`,
   - `data-testid`, `data-test`, and similar test hooks,
   - ARIA role and accessible name,
   - tag name and input type without value,
   - short visible label,
   - bounding box,
   - frame path if the element is inside an iframe,
   - shallow ancestry with stable attributes.

5. Add artifact detail levels.

   `--keep-artifact` should default to a minimal artifact and allow a separate
   debug level for deeper locator context. Minimal mode should capture command
   ID, backend, URL origin or redacted URL, page title if allowed, selector,
   role, label, bounds, and clicked status.

6. Add command lifecycle metadata.

   Include timestamps for command creation, extension pickup, pre-click
   snapshot, click attempt, and result receipt. This makes delayed, missed, or
   duplicate commands visible.

7. Add an integration fixture test.

   Unit tests cover serialization, but the browser bridge needs a fixture that
   verifies the actual sequence: report candidates, queue command, extension
   polls command, element click runs, command result is saved.

## Additional Recommendations

### Artifact Schema

- Version artifacts with `schema_version` so replay tools can evolve safely.
- Include `artifact_type`, such as `dom-click-result`.
- Include `requested_action` and `observed_action` separately.
- Include `result_status` values like `queued`, `received`, `matched`,
  `clicked`, `missing-selector`, `navigation-likely`, and `timeout`.
- Include `source` fields for each locator, such as `candidate-report`,
  `pre-click-snapshot`, or `post-click-observation`.
- Store the artifact path in the CLI result when known.
- Add a compact artifact summary to the JSONL trace without duplicating the full
  artifact.

### Locator Quality

- Score locator stability before saving it as primary. Prefer IDs, test hooks,
  roles, and stable labels over positional or class-only selectors.
- Record why a locator was chosen, not just the final selector.
- Detect generated-looking class names and mark them as low confidence.
- Include a locator fallback list in priority order.
- Normalize labels by trimming whitespace and limiting length.
- Record whether the element was visible, enabled, and within the viewport.
- Capture whether another element visually overlapped the target.
- Record if the element was inside shadow DOM and whether the selector can
  reach it from the content script.

### Browser Context

- Record tab URL with a redaction policy. Consider storing origin plus path by
  default and query strings only in debug mode.
- Record page title only when artifact detail policy allows it.
- Record viewport size and device pixel ratio.
- Record scroll position because viewport-relative bounds are otherwise
  ambiguous.
- Include frame URL/title redacted under the same URL policy when clicking in
  iframes.
- Include extension version and bridge protocol version.
- Include Chrome profile name only if explicitly allowed; otherwise keep
  browser profile data out of artifacts.

### Confirmation And Observability

- Add a small pending-command registry in the bridge with command IDs, created
  time, target filters, and expected selector.
- Add a `GET /command-status?id=...` endpoint or file-backed status read for the
  CLI to wait on.
- Write result artifacts atomically through a temporary file rename.
- Add duplicate-result handling so repeated extension reports do not create
  multiple artifacts for one command.
- Include a failure artifact when the selector does not match, when the tab
  target does not match, or when the command expires.
- Add a bridge startup status endpoint for health checks.
- Expose a concise `screen-agent artifacts list` command after the artifact
  format stabilizes.

### Safety And Privacy

- Validate all `/command-result` fields server-side and ignore unexpected large
  payloads.
- Cap string lengths and object sizes before writing artifacts.
- Redact obvious secrets from labels, titles, URLs, and attributes.
- Never store input values, textarea values, selected option text, file paths
  from file inputs, clipboard contents, cookies, local storage, session storage,
  or response bodies.
- Avoid collecting full `innerText`; use the same bounded label extraction that
  candidate reports already use.
- Add denylist handling for sensitive pages such as password managers, banking,
  healthcare, and identity-provider pages.
- Add an artifact retention policy and cleanup command.
- Keep `.screen-agent/` ignored by git and add tests that no artifact paths
  escape that directory.
- Require explicit approval before exporting artifacts outside the repo or
  sending them to any external model/provider.

### Replay And Future Automation

- Treat artifacts as evidence, not automatic replay approval.
- Build replay as a dry-run planner first: load artifact, inspect current DOM,
  rank candidate matches, and propose one action.
- Require user confirmation before any replayed click.
- Prefer extension DOM actions for browser replay and keep cursor replay as a
  fallback only behind the same safety gates.
- Track whether the target is semantically the same element, not just the same
  coordinates.
- Store enough locator evidence to generate browser automation snippets for
  Playwright, Selenium, or a future screen-agent extension API.
- Add a fixture-driven replay benchmark with known page variants to measure
  locator robustness.

### Developer Experience

- Print the artifact path in CLI output when a confirmed result exists.
- Print "queued, awaiting extension result" versus "clicked" distinctly.
- Add examples to the README for artifact capture and inspection.
- Add a small JSON schema file for DOM click artifacts.
- Add tests for timeout, selector-missing, duplicate result, oversized payload,
  and redaction.
- Add extension-side console logs only behind a debug flag to avoid noisy normal
  operation.
- Add docs that clearly explain that DOM artifacts are useful for diagnostics
  and replay planning, but do not prove that the user's workflow succeeded.

## Suggested Build Order

1. Pending command registry and result validation.
2. CLI wait-for-result with timeout and accurate `executed` semantics.
3. Pre-click artifact result plus `sendBeacon` fallback.
4. Artifact schema versioning and minimal/debug detail levels.
5. Rich locator fallback list and locator quality scoring.
6. Integration fixture for the full extension bridge flow.
7. Artifact list/show commands.
8. Dry-run replay planner based on saved artifacts.

## Implementation Status

Completed:

- Pending DOM command registry with bridge-issued command IDs.
- Validated `/command-result` handling tied to pending command IDs.
- DOM click confirmation wait with timeout and accurate `executed` semantics.
- Pre-click extension result reporting using `sendBeacon` with fetch fallback.
- Versioned DOM click artifact schema.
- Minimal/debug artifact detail mode.
- URL redaction, string capping, and oversized POST rejection.
- Sensitive-domain artifact suppression for configured high-risk hosts.
- Richer element snapshots with locator candidates, viewport, scroll, visibility,
  enabled state, and shallow ancestry in debug mode.
- `screen-agent artifacts list`, `show`, `replay`, and approval-gated `clean`.
- Dry-run replay planner that ranks current DOM candidates from saved artifact
  evidence.
- Fixture-driven replay locator benchmark with selector-drift scenarios.
- Approval-gated artifact export command.
- Expanded sensitive-domain defaults plus env and CLI extensions.
- Unit coverage for artifact helpers, bridge validation, replay planning, and
  an HTTP bridge command/result flow.
- JSON Schema files for DOM command and click artifact payloads in `schemas/`.
- Duplicate command results are rejected after the first accepted result.
- Fixture-page bridge flow verified with the exact `content.js` through Chrome
  DevTools Protocol: candidates, approved DOM click, confirmation, artifact, and
  page result update.
- `scripts/verify_dom_fixture.py` automates the fixture bridge flow with an
  isolated Chrome profile.
- `bridge serve-dom` honors configured DOM state and registry paths, which keeps
  tests and custom runtime directories aligned.

Still worth improving:

- Automate the real unpacked extension checklist in
  [`docs/browser-extension-verification.md`](browser-extension-verification.md)
  in an environment that can load and control Chrome extensions without DevTools
  injection.
