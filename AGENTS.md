# AGENTS.md — Zammad Maintenance Service Form app

Handoff file for any agent (or human) continuing this project. Read fully before changing code.
Last updated: 2026-11-20 (from a code read; no prior session history existed).

## 1. What this is

FastAPI service deployed beside a self-hosted **Zammad** at `https://schoolnetict.com.et`.
Context: Ministry of Education / ChinaICTC contract (private cloud for 300 secondary schools + 10 universities, maintenance & warranty phase). SchoolNet ICT support staff close tickets in Zammad; this app then:

1. Generates a numbered **Maintenance Service Form** PDF (`MSF-<year>-<5-digit seq>`, e.g. `MSF-2026-00011`) from the closed ticket.
2. Lets staff/schools find it, edit text, download it, upload the **signed + stamped scan**, and tracks review ("Accept"/"Reject") → "Signed Document Collected".

Served publicly at `https://schoolnetict.com.et/forms/` (nginx → `127.0.0.1:8088` → container port 8000).

## 2. Layout

```
app/main.py            FastAPI routes (≈665 lines): search UI, docs CRUD, signed upload/review, admin, webhook
app/config.py          pydantic-settings (.env). All knobs live here.
app/site_auth.py       Login = the user's existing Zammad browser session (forwards cookie to /api/v1/users/me)
app/access_control.py  SQLite roles: read_only | edit | full (+ signed-toggle flag); .env-seeded superadmins
app/doc_registry.py    SQLite `documents` table, numbering, overrides, signed file, reopen/reset, search, soft delete
app/number_register.py xlsx register of every number ever issued (Active/Deleted/Missing gaps)
app/ticket_to_form.py  Zammad ticket -> FormContext (issue, resolution, school, dates, support giver)
app/pdf_generator.py   WeasyPrint render of templates/form.html
app/sync.py            sync_document_with_ticket(): single entry for generate / reopen / re-close logic (global asyncio lock)
app/reconciler.py      5-min loop comparing Zammad tickets vs documents (safety net for missed webhooks); CLI backfill
app/sync_log.py        sync events + state for the Sync Status admin panel
app/audit_log.py       who did what (search via /admin/audit)
app/zammad_client.py   httpx client, 30s timeout + retries (host network is flaky)
app/school_lookup.py   School Name+Region -> School ID from xlsx (app/lookup/school_ids.xlsx, mounted volume)
app/regenerate_all.py  one-off: re-render all PDFs after a template fix
app/templates/         form.html (PDF), search.html (820-line single-page UI)
deploy/schoolnetict.com.et   nginx site config (Certbot-managed) incl. /forms/ proxy
doc/                   original form .docx, school list xlsx, screenshots
doc/user_guide/        client user guide (docx+pdf) + build/ scripts (build_guide.py, render_assets.py)
Dockerfile, docker-compose.yml, requirements.txt, .env(.example)
```

Stack: Python 3.12, FastAPI 0.115, uvicorn, httpx, Jinja2, WeasyPrint 62.3 (+pydyf 0.11), openpyxl, SQLite (in `OUTPUT_DIR`, prod = `/srv/output` ← host `/home/zammad/files/zammad-pdf-app-output`).

## 3. Core flows

- **Trigger**: Zammad webhook `POST /webhook/ticket-closed` (Basic Auth `WEBHOOK_USERNAME/PASSWORD` or `X-Webhook-Secret`). Answers immediately; work runs in a background task with 3 retries. Payload may be bare ticket or `{ticket:{...}}`.
- **Safety net**: `reconciler` every `RECONCILE_INTERVAL_SECONDS` (300). Zammad drops a webhook after 5 failures. Tickets closed before `RECONCILE_SINCE` (2026-10-30) with no document are ignored; backfill deliberately: `python -m app.reconciler --since YYYY-MM-DD [--dry-run]`.
- **Sync rules** (`sync.py`): not closed + has doc → "reopened" (reset collected status, signed scan, edits); closed → (re)generate PDF; re-close after seen reopen keeps edits/uploads; close-time changed with no seen reopen → reset first. Deleted docs are never recreated.
- **Form content**: issue = first Customer article; resolution = last *internal Agent* article; status always "Complete"; completion date = `last_close_at` (not `close_at`, which only records first close). Manual overrides in DB win.
- **Numbers**: sequential per year, never reused; deletion = tombstone row.
- **Signed scan**: school or ticket's support giver uploads (pdf/jpg/png, ≤15 MB) → pending review → reviewer Accepts (collected) or Rejects with reason (file archived, re-upload required). Replaced/rejected files are archived, never deleted.
- **Roles**: Zammad Admin/Agent → `access_control` role (default `edit` = own tickets only; `full` = all; `read_only`). Zammad Customer = "school" role, own org's docs only, can upload but never edit. Separate allow-lists in `.env`: `SIGNED_TOGGLE_LOGINS`, `DOCUMENT_DELETE_LOGINS` (not editable in UI, not implied by full), `NUMBER_REGISTER_LOGINS`, `FULL_ACCESS_LOGINS` (protected superadmins).
- `WRITE_BACK_TO_ZAMMAD=false`: app never writes to Zammad (`add_internal_note` exists but is unused). Everything else is read-only towards Zammad.

## 4. Operations

- Deploy: `docker compose up -d --build` on the Zammad host (container `zammad-pdf-app`, restart unless-stopped). `extra_hosts: schoolnetict.com.et:host-gateway` is deliberate — looping through the public internet caused intermittent timeouts shown as "not logged in". Don't remove.
- Dockerfile quirks: apt timeout/retry config (flaky mirror); Noto Sans Ethiopic font downloaded from GitHub for Amharic text. Keep both.
- Rebuild all PDFs: `docker exec zammad-pdf-app python -m app.regenerate_all`.
- Server access details are kept OUT of this repo, in `.local/SERVER.md` (git-ignored; never publish). Read it before any deploy and ask the owner first.
- Tests: `pip install -r requirements.txt pytest && pytest -q` (no Zammad needed). CI: `.github/workflows/tests.yml`.
- Docs live in `README.md` and `docs/` (user manual, admin guide, technical, security); update them with behaviour changes and note it in `CHANGELOG.md`.
- Local run needs `.env` (copy `.env.example`) and `output/` dir. No tests exist.
- Env: `ZAMMAD_URL, ZAMMAD_TOKEN, WEBHOOK_SECRET, WEBHOOK_USERNAME, WEBHOOK_PASSWORD, SCHOOL_LOOKUP_PATH, WRITE_BACK_TO_ZAMMAD, SITE_USERNAME, SITE_PASSWORD` (+ optional ones in `config.py`). `.env` contains real secrets — never print, commit or paste.

## 5. Status (as of 2026-11-20)

- Feature-complete and apparently live in production. Last code changes 2026-11-02 (`main.py`, `doc_registry.py`); last big hardening wave 2026-10-30 (reconciler, sync log, reopen/re-close, reject-signed, access roles).
- User guide v1.0 (docx + PDF, 2026-11-02) written for schools; contact details are inside `build_guide.py`.
- Sample artifacts: `Form_Maintenance-Service_MSF-2026-00011_Ticket-45051.pdf` (root).

## 6. Known gaps / ideas (unverified priorities — confirm with owner)

- Git + public GitHub repo now exist; every change is a commit. Never commit `.env`, `doc/`, `.local/`, scans, PDFs or real school data (see `.gitignore`).
- Tests exist only for registry/access; add route tests (fake Zammad) and `sync.py` state-machine tests next.
- Codex review follow-ups not done: reconciler skips closed tickets without organisation (intended?); PDF download restriction is header-only; full-access users cannot upload scans though a docstring implied it; reconciler lists all tickets each cycle.
- Zammad write-back (attach PDF / post note) is disabled; decide if wanted.
- `SITE_USERNAME/SITE_PASSWORD` in config/.env may be leftovers from before Zammad-session login — verify usage, remove if dead.
- `app/__pycache__/doc_numbering.cpython-314.pyc` is stale (module renamed to `number_register`/`doc_registry`).
- `_strip_html` in ticket_to_form is regex-based; HTML entities (`&amp;` etc.) are not decoded.
- `materials` table in form is 3 empty rows (placeholder).
- `main.py` is large; consider splitting routers (admin / documents / signed).

## 7. Conventions for agents

- Keep it read-only towards Zammad unless the owner enables write-back.
- Never reuse or renumber document numbers; never hard-delete documents or archived scans.
- Don't weaken access checks: schools must never see other orgs' docs; delete/register privileges stay env-only.
- Respect the long Zammad timeouts/retries; the host network spikes.
- Verify changes by rendering a PDF (`/tickets/{id}/form`) and checking Amharic text, not just by reading code.
- Ask before: deploying, deleting data, changing `.env`, editing nginx, touching the production SQLite DB.
- User's global preference: plans must be extremely concise (grammar sacrificed), ending with a list of unresolved questions.

## 8. Memory (decisions & facts not obvious from code)

- 2026-11-20: Project had no prior Claude session history; this file was reconstructed from code, timestamps and docs only. Anything in §5–6 about priorities is inferred.
- Owner: SchoolNet ICT project. Client-facing support contact is named in the user guide.
- Prod hostname `schoolnetict.com.et`; app path prefix `/forms/`; host data dir `/home/zammad/files/zammad-pdf-app-output`.
- 2026-12-04: Search has a completion date range (From/To + quick periods); API accepts DD-MM-YYYY or YYYY-MM-DD.
- 2026-12-04: Ministry hand-in tracking: only `MINISTRY_SUBMIT_LOGINS` (owner + Mr. Wang, env-only) can mark a Collected form's hard copy as submitted to the Ministry; requires Collected; not reset on ticket reopen (physical fact); hidden from schools.
- Test on the real server (owner's request): no Zammad locally. Unit tests run locally, then UI is checked on the live site via the owner's signed-in browser.
- Add new decisions here as dated one-liners (what + why).
