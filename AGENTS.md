# screen-agent Agent Instructions

- Work directly and pragmatically in this repo.
- Read `README.md`, `docs/plan.md`, and `docs/safety.md` before implementation.
- Keep this project Mac-first unless the user explicitly expands platform scope.
- Do not add real clicking, typing, screenshot capture, or file actions without preserving safety gates.
- Never commit secrets, auth tokens, API keys, SSH private keys, browser profiles, raw app state, screenshots with sensitive content, or `.env` files.
- Treat browser profiles, cookies, local storage, passwords, and keychains as off-limits.
- Prefer one UI action per observation cycle. Do not plan long chains of coordinates.
- Stop and request confirmation before actions that delete data, submit forms, send messages, install software, make purchases, change account settings, create API/OAuth keys, or transmit sensitive data.
- Keep logs minimal and redact sensitive values.
- Add tests for non-UI logic before wiring it into live desktop control.
