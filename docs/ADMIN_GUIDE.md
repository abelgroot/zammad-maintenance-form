# Administrator guide

## 1. Requirements

- A running Zammad (tested with its standard nginx + Rails install) reachable from the host.
- Docker + Docker Compose on that host (or Python 3.12 + Pango/Cairo for WeasyPrint).
- A Zammad **API token** (Profile → Token Access) of an account that can read tickets, articles, users and organisations. The app only ever reads from Zammad.
- A School-ID lookup workbook (`school_ids.xlsx`: school name + region → School ID) mounted at `app/lookup/`.

## 2. Configuration (`.env`)

Copy `.env.example` to `.env`. **Never commit `.env`.**

| Variable | Purpose |
|----------|---------|
| `ZAMMAD_URL` | Base URL of Zammad, e.g. `https://help.example.org` |
| `ZAMMAD_TOKEN` | API token (read access) |
| `WEBHOOK_USERNAME` / `WEBHOOK_PASSWORD` | HTTP Basic credentials Zammad's webhook must send |
| `WEBHOOK_SECRET` | Alternative header secret (`X-Webhook-Secret`), handy for `curl` tests |
| `SCHOOL_LOOKUP_PATH` | Path to the School-ID workbook inside the container |
| `WRITE_BACK_TO_ZAMMAD` | Safety switch; keep `false` (the app never writes to Zammad) |
| `FULL_ACCESS_LOGINS` | Bootstrap administrators (comma-separated Zammad logins). **Required** – nobody can administer without it. Protected: can only be changed here. |
| `SIGNED_TOGGLE_LOGINS` | Seed list of reviewers who may Accept/Reject (later managed in the Access panel) |
| `DOCUMENT_DELETE_LOGINS` | Who may delete documents. Env-only, not editable in the UI |
| `NUMBER_REGISTER_LOGINS` | Who may download the number register. Env-only |
| `MINISTRY_SUBMIT_LOGINS` | Who may mark a signed hard copy as handed in to the Ministry. Env-only |
| `RECONCILE_ENABLED` / `RECONCILE_INTERVAL_SECONDS` / `RECONCILE_SINCE` | 5-minute safety net; tickets closed before `RECONCILE_SINCE` (YYYY-MM-DD) with no document are ignored |
| `OUTPUT_DIR` | Where PDFs, scans and SQLite files live (`/srv/output` in Docker) |
| `CONTRACT_TITLE` | Banner text printed on every form |

`SITE_USERNAME` / `SITE_PASSWORD` appear in the example file for historical reasons and are not used by the current code.

## 3. Deploy

```bash
git clone <repo> && cd <repo>
cp .env.example .env && $EDITOR .env
mkdir -p app/lookup && cp school_ids.xlsx app/lookup/
docker compose up -d --build
curl -s http://127.0.0.1:8088/health     # {"status":"ok",...}
```

`docker-compose.yml` publishes the app on `127.0.0.1:8088` only and mounts the output directory
from the host. It maps the public hostname to the host gateway (`extra_hosts`) so the app talks to
Zammad's own nginx locally instead of going out to the internet and back; keep this.

### nginx

Add the `/forms/` block from `deploy/schoolnetict.com.et` to your Zammad server block (it redirects
`/forms` → `/forms/` and proxies to `127.0.0.1:8088`, 20 MB body limit, 300 s timeout). Reload nginx.

### Zammad webhook

In Zammad **Admin → System → Webhooks** create a webhook:

- Endpoint: `https://<your-host>/forms/webhook/ticket-closed`
- Basic authentication: the `WEBHOOK_USERNAME` / `WEBHOOK_PASSWORD` values
- Then in **Admin → Manage → Trigger** add a trigger that fires this webhook when a ticket is updated and its state **is closed** (add a second one, or widen it, for state changes *from* closed so reopens are noticed). Even without perfect triggers, the reconciler corrects things within `RECONCILE_INTERVAL_SECONDS`.

Test: `curl -u user:pass -X POST https://<host>/forms/webhook/ticket-closed -H 'Content-Type: application/json' -d '{"ticket":{"id":123}}'` → `{"status":"accepted"}`.

## 4. First start checklist

1. Sign in to Zammad as a login listed in `FULL_ACCESS_LOGINS`, open `/forms/`.
2. Open **Access** and add agents with the right roles; grant *accept* permission to reviewers.
3. Open **Sync status** → **Sync now** to confirm Zammad connectivity.
4. Optional backfill of older tickets: `docker exec zammad-pdf-app python -m app.reconciler --since 2026-01-01 --dry-run`, then without `--dry-run`.

## 5. Routine operations

| Task | Command |
|------|---------|
| Logs | `docker logs -f zammad-pdf-app` |
| Restart | `docker compose restart` |
| Update | `git pull && docker compose up -d --build` |
| Rebuild all PDFs after a template change | `docker exec zammad-pdf-app python -m app.regenerate_all` |
| Fill ticket creation times for older documents (read-only towards Zammad) | `docker exec zammad-pdf-app python -m app.backfill_created [--dry-run]` |
| Force sync of missed tickets | UI **Sync now**, or `python -m app.reconciler` |

## 6. Backup & restore

Everything that matters is in the output directory: `doc_numbers.sqlite3` (documents, numbers,
access grants), `*.pdf`, `signed/` (scans and archived versions), `deleted/` and the audit/sync data.
Back up the whole directory (stop the container or use `sqlite3 .backup` for a consistent copy).
Restore by copying it back and starting the container. Never delete the SQLite file: it holds the
number counters that guarantee numbers are never reused.

## 7. Upgrading from a version with default logins in code

Older versions had admin logins as defaults in `config.py`. They now come **only** from `.env`.
Before redeploying, add `FULL_ACCESS_LOGINS`, `SIGNED_TOGGLE_LOGINS`, `DOCUMENT_DELETE_LOGINS` and
`NUMBER_REGISTER_LOGINS` to the server's `.env`, otherwise nobody will have admin rights.

## 8. Troubleshooting

| Symptom | Likely cause / fix |
|---------|--------------------|
| "cannot reach Zammad to verify login" (503) | App cannot reach `ZAMMAD_URL`; check `extra_hosts`, DNS, Zammad up |
| Users see "not logged in" although signed in | Cookie not forwarded: the Forms page must be on the **same host** as Zammad |
| No document after closing | Check Sync status for errors; verify token permissions; press Sync now |
| Webhook 401 | Wrong Basic Auth / secret |
| Amharic shows boxes in the PDF | Ethiopic font missing in the image: rebuild (the Dockerfile downloads Noto Sans Ethiopic) |
| `database is locked` | Rare under heavy load; the DB uses WAL and a 30 s timeout—retry; check disk space |
