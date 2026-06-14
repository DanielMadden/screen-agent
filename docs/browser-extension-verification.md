# Browser Extension Verification

Use this checklist to verify the real unpacked Chrome extension flow against the
local safe fixture. This is required when changing `extension/chrome-extension`
or the DOM bridge protocol.

## Setup

1. Start the DOM bridge:

   ```bash
   screen-agent bridge serve-dom
   ```

2. Serve the fixture over HTTP:

   ```bash
   cd fixtures
   python3 -m http.server 8010 --bind 127.0.0.1
   ```

3. Open Chrome with a temporary profile and the unpacked extension:

   ```bash
   /Applications/Google\ Chrome.app/Contents/MacOS/Google\ Chrome \
     --user-data-dir="$PWD/../.screen-agent/tmp-chrome-profile" \
     --load-extension="$PWD/../extension/chrome-extension" \
     --no-first-run \
     --no-default-browser-check \
     http://127.0.0.1:8010/safe-click-fixture.html
   ```

   Do not use a normal browser profile for this verification.

## Expected Checks

Automated local fixture verification:

```bash
.venv/bin/python scripts/verify_dom_fixture.py
```

Expected output includes `ok: true`, `clicked: true`, and `fixture_result:
Clicked Test Button`.

1. Confirm fresh DOM candidates are visible:

   ```bash
   screen-agent inspect \
     --backend dom \
     --target-url 127.0.0.1:8010 \
     --target-title "screen-agent Safe Click Fixture"
   ```

   Expected: candidates include `Test Button`, `Save Draft`, `Search`, and
   `Details Link`.

2. Confirm a DOM click is extension-backed and artifacted:

   ```bash
   screen-agent click \
     "click the test button" \
     --backend dom \
     --target-url 127.0.0.1:8010 \
     --target-title "screen-agent Safe Click Fixture" \
     --approve \
     --keep-artifact \
     --artifact-detail debug
   ```

   Expected:

   - `result.executed` is `true`.
   - `result.after.result_status` is `clicked`.
   - `result.after.artifact_path` points under
     `.screen-agent/artifacts/dom-clicks/`.
   - The artifact has `schema_version: 1`, `artifact_type:
     dom-click-result`, `backend: dom`, and `clicked: true`.

3. Confirm stale tab entries are ignored:

   ```bash
   screen-agent inspect --backend dom --target-title "screen-agent Safe Click Fixture"
   ```

   If no active tab is reporting that title within
   `SCREEN_AGENT_DOM_REGISTRY_MAX_AGE_SECONDS`, expected output includes a
   `No fresh DOM tab matched...` note instead of using an old registry entry.

## Current Local Attempt

On 2026-06-05, Codex verified the bridge, fixture server, stale-entry guard, and
fixture URL loading locally. The available in-app browser surface was
unavailable, and the Node runtime did not include Playwright. Temporary Chrome
launches with isolated profiles and the unpacked extension did not automatically
produce fresh extension reports in `.screen-agent/dom/tabs.json`, even after
making page host access explicit in the manifest.

Codex then injected the exact `extension/chrome-extension/content.js` file into
the fixture page through Chrome DevTools Protocol. That verified the content
script logic, bridge reporting, command polling, click execution, result
confirmation, and artifact writing against the real fixture page:

- `screen-agent inspect --backend dom --target-url 127.0.0.1:8010` returned
  fresh fixture candidates.
- `screen-agent click "click the test button" --backend dom --target-url
  127.0.0.1:8010 --target-title "screen-agent Safe Click Fixture" --approve
  --keep-artifact --artifact-detail debug` returned `executed: true`.
- The fixture output changed to `Clicked Test Button`.
- The saved artifact had `schema_version: 1`, `artifact_type:
  dom-click-result`, `backend: dom`, `result_status: clicked`, and
  `clicked: true`.
- This flow is now captured by `scripts/verify_dom_fixture.py`.

The code-level HTTP bridge integration test covers command polling and result
persistence. A fully automatic unpacked-extension injection run should still be
performed manually or in CI with an extension-capable browser runner.
