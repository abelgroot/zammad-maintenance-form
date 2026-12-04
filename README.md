# Zammad Maintenance Service Form

A small web service that runs alongside a self-hosted [Zammad](https://zammad.org) help desk.
When a support ticket is **closed**, it automatically produces a numbered, print-ready
**Maintenance Service Form** (PDF). Staff and schools then use a simple web page to find the
form, correct its text, download it, and track the **signed and stamped paper copy** until it is
collected and accepted.

It was built for an Ethiopian school-connectivity maintenance programme (secondary schools and
universities under a Ministry of Education contract), where every completed support visit must be
backed by a signed paper form. The forms are in English with Amharic (Ethiopic) text supported.

## What it does

| Step | What happens |
|------|--------------|
| 1. Ticket closed | Zammad sends a webhook (or a 5-minute safety-net job notices the ticket). |
| 2. Form generated | A PDF is rendered from the ticket: school, region, School ID, dates, issue, resolution, support person. It gets a permanent number such as `MSF-2026-00011`. |
| 3. Search & review | Staff and schools sign in with their **existing Zammad account** and find forms at `/forms/`. |
| 4. Signed copy | The school (or the support agent) prints, signs, stamps and uploads a scan (PDF/JPG/PNG). |
| 5. Accept / Reject | A designated reviewer accepts the scan (document becomes **Collected**) or rejects it with a reason so a corrected scan is uploaded. |
| 6. Reopened tickets | If the ticket is reopened, the document resets and is rebuilt when the ticket is closed again. |

Key properties: sequential document numbers that are never reused, read-only towards Zammad,
full audit log, role-based access (agents see/edit their own tickets, schools only their own
organisation), and a registry export that explains every number ever issued.

## Documentation

- [Staff user manual](docs/USER_MANUAL.md) – for support agents, reviewers and administrators (schools have a separate illustrated guide)
- [Administrator guide](docs/ADMIN_GUIDE.md) – install, configure, deploy, back up, troubleshoot
- [Technical documentation](docs/TECHNICAL.md) – architecture, data model, API, workflows
- [Security notes](docs/SECURITY.md) – threat model, controls, how to report an issue
- [Changelog](CHANGELOG.md)
- [AGENTS.md](AGENTS.md) – handoff notes for AI coding agents / new maintainers

## Quick start (development)

Requirements: Python 3.12, and for PDF rendering the WeasyPrint system libraries (Pango/Cairo).
Docker is the easiest way to get everything.

```bash
cp .env.example .env          # fill in ZAMMAD_URL, ZAMMAD_TOKEN, webhook credentials, admin logins
docker compose up -d --build  # serves on 127.0.0.1:8088
curl http://127.0.0.1:8088/health
```

Run the tests (no Zammad or PDF libraries needed):

```bash
pip install -r requirements.txt pytest
pytest -q
```

Production runs behind nginx under `/forms/` of the Zammad host; see
[`deploy/`](deploy/schoolnetict.com.et) and the [administrator guide](docs/ADMIN_GUIDE.md).

## Tech stack

Python 3.12 · FastAPI · httpx · Jinja2 · WeasyPrint · SQLite (WAL) · plain HTML/JS front end · Docker.

## Project layout

```
app/            FastAPI application (routes, sync, PDF, access control, SQLite stores)
app/templates/  form.html (the PDF) and search.html (the web UI)
tests/          pytest suite
deploy/         example nginx configuration
docs/           user, admin, technical and security documentation
```

## Status & licence

In production use. No licence has been chosen yet, so by default all rights are reserved;
add a `LICENSE` file if you want others to reuse the code. The two logos under
`app/static/img/` belong to their respective organisations.
