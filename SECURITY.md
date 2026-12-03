# Security

`screen-agent` can inspect and control desktop interfaces. Treat installation
and tool access as equivalent to granting local automation privileges.

## Reporting a vulnerability

Please report suspected vulnerabilities privately through GitHub Security
Advisories rather than a public issue. Do not include credentials, browser
profiles, screenshots, cookies, tokens, or other private user data in a report.

## Operating guidance

- Test with the included safe fixture before using live websites.
- Prefer DOM or Accessibility backends over physical cursor control.
- Keep the localhost DOM bridge private.
- Do not retain screenshots or detailed artifacts from sensitive pages.
- Review commands and targets before passing `--approve`.
- Use a separate browser profile for automation.

See `docs/safety.md` for the complete project safety model.
