# Safety Rules

## Hard Stops

The agent must not proceed without explicit user confirmation immediately before actions that can:

- delete local or cloud data,
- submit forms or send messages,
- make purchases or financial transactions,
- change account, security, password, VPN, or system settings,
- install or run newly acquired software,
- create API keys, OAuth apps, or persistent access tokens,
- upload files or transmit sensitive data,
- interact with CAPTCHA or bypass browser/security warnings.

## Sensitive Data

Do not collect, log, commit, or transmit:

- passwords, one-time codes, API keys, auth tokens, private keys, seed phrases, or cookies,
- browser profiles, local storage, keychain data, or raw app state,
- financial, legal, medical, HR, or precise-location data,
- screenshots containing sensitive personal or account information unless the user explicitly approves the exact destination and purpose.

## Operating Defaults

- Take one action, then observe again.
- Prefer dry-run mode until the action planner is reliable.
- Require visible target confirmation before clicking coordinates.
- Prefer DOM, Accessibility, or app-native actions before physical cursor
  fallback.
- Require a modal control lease before physical cursor fallback in normal use.
- Pause and preserve last-step state when sustained user movement is detected
  during a cursor lease.
- Stop when the UI is ambiguous, a modal asks for confirmation, or a task reaches a risky boundary.
- Keep an audit log of high-level actions, not sensitive screen contents.
