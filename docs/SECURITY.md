# Security notes

## Model

- **Authentication**: the user's own Zammad session cookie is forwarded to Zammad's
  `/api/v1/users/me`. No passwords are stored here. The verified identity is cached for 30 s,
  so a sign-out or deactivation takes effect within 30 seconds.
- **Authorisation**: server-side on every route (see `docs/TECHNICAL.md` §5). The UI hides buttons
  but the API enforces the rules. Schools are restricted to their own organisation.
- **Webhook**: HTTP Basic or shared-secret header, compared in constant time.
- **Data**: SQLite and files on the host volume; the app never writes to Zammad.

## Controls in place

| Risk | Control |
|------|---------|
| CSRF (cookie auth) | State-changing requests must carry an `Origin`/`Referer` matching the host, else 403 |
| XSS in the web UI | All server data is HTML-escaped before insertion; no user data in inline JS strings |
| HTML/URL injection in PDFs | Jinja autoescape enabled for the form template |
| Malicious uploads | Content-type allow-list **and** magic-byte check (`%PDF-`, JPEG, PNG), 15 MB hard cap read incrementally, fixed server-generated file names (no path traversal) |
| Lost evidence | Replaced/rejected scans are archived, deleted documents are moved to `deleted/`, numbers are never reused |
| SQL injection | Parameterised queries; LIKE wildcards escaped |
| Clickjacking / sniffing | `X-Frame-Options: SAMEORIGIN`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin` |
| Privilege creep | Delete and number-register rights are env-only; bootstrap admins are protected |
| Secrets | `.env` is git-ignored; no personal logins in code |

## Known limitations / recommendations

- PDF **download** restriction is a convenience, not DRM: anyone who may *view* a form can save it from the viewer.
- Scans are stored unencrypted on disk; protect the host and backups.
- Consider rate limiting at nginx (`limit_req`) for `/forms/`.
- Keep `ZAMMAD_TOKEN` read-only and rotate it if the server is ever exposed.
- Dependencies are pinned; review them periodically (WeasyPrint, FastAPI, Jinja2).

## Reporting a vulnerability

Please open a private security advisory on the GitHub repository (Security → Report a vulnerability)
rather than a public issue.
