# Changelog

## Unreleased

### Added
- **Ticket created** column (date and time, local) with Created From / To filters and an Excel column. Existing documents are filled in with `python -m app.backfill_created`; until then they show the request date.
- Filter by support giver (dropdown of names on existing forms).
- Simple / Advanced filter modes (remembered per browser).
- Staff user manual rewritten (filters, Excel, Ministry hand-in, roles, everyday recipes); corrected the claim that Accept works without an upload.
- Export to Excel of the filtered list (all matches); the signed-scan ZIP button is renamed "Export scans".

### Security
- Excel exports (incl. the number register) neutralise cell values starting with `=`, `+`, `-`, `@` (formula injection).
- **Ministry hand-in tracking**: designated users (`MINISTRY_SUBMIT_LOGINS`) mark a Collected form's hard copy as submitted to the Ministry (date + who, audited, undoable); new Ministry column and filter for staff.
- Search by completion date range (From / To) with quick periods (Today, This week, This month, Last month, This year), replacing the single-date filter.

## 2026-11-20

### Security
- Jinja autoescape for the PDF template; HTML-escape every field in the web UI; remove injectable inline handlers.
- CSRF protection via Origin/Referer check on state-changing requests.
- Uploads verified by magic bytes, read with a hard size cap, never overwrite an earlier scan.
- Constant-time comparison of the webhook shared secret.
- Hardening response headers.
- A webhook shared secret left at a published placeholder value is rejected.
- Administrator logins moved out of code defaults into `.env` (public-release hygiene).

### Performance
- SQLite schema/migrations/seed run once per process (not per call); WAL mode.
- Zammad identity lookup cached for 30 s; ticket articles fetched in parallel.
- PDF rendering moved off the async event loop; logo data URIs cached.

### Fixed
- Date-range search compared `DD-MM-YYYY` as text (wrong across months/years).
- Exact document lookup; `%`/`_` in search terms are now literal.
- Manual form route could regenerate a deleted document.
- School names with apostrophes broke row buttons.
- Accept/Undo errors were silently ignored; 100-row cap is now stated; ticket listing no longer stops at 10 000.

- Container clock was UTC while users are on UTC+3, so the Sync panel showed a false "Overdue" and forms were stamped 3 h early; `TZ=EAT-3` set in docker-compose.

### Added
- README, user manual, administrator guide, technical and security documentation.
- pytest suite and GitHub Actions workflow.

## 2026-11-02 – 1.0 user guide, signed-scan review flow (Accept/Reject), access roles
## 2026-10-30 – reconciler safety net, sync log, reopen/re-close handling
## 2026-09 – initial release: PDF generation, numbering, search UI, Zammad login
