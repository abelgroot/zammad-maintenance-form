# Technical documentation

## 1. Architecture

```
 Browser ──HTTPS──► nginx (Zammad host) ──/forms/──► uvicorn/FastAPI (container, :8000 → host 127.0.0.1:8088)
                         │                                   │
                         └──► Zammad (Rails)  ◄── REST (token, read-only) ──┤
 Zammad webhook ──POST /forms/webhook/ticket-closed──────────►│            ├─ SQLite (WAL)  OUTPUT_DIR/doc_numbers.sqlite3
 Reconciler loop (every 5 min) ───────────────────────────────┘            ├─ PDFs          OUTPUT_DIR/MSF-…_ticket-N.pdf
                                                                            └─ Scans         OUTPUT_DIR/signed/, deleted/
```

Single process, single container. Blocking work (PDF rendering) runs in worker threads;
SQLite connections are short-lived per call.

## 2. Modules (`app/`)

| Module | Responsibility |
|--------|----------------|
| `main.py` | FastAPI app: routes, CSRF/headers middleware, permission helpers, webhook handling |
| `config.py` | Settings from environment / `.env` (pydantic-settings) |
| `site_auth.py` | Identity = Zammad session; maps Zammad roles to `SiteUser`; 30 s identity cache |
| `access_control.py` | `access_grants` table, roles `read_only`/`edit`/`full`, reviewer flag, env allow-lists |
| `doc_registry.py` | `documents` + `year_counters` tables; numbering, overrides, signed-file state, reset, search, soft delete |
| `ticket_to_form.py` | Ticket → `FormContext` (issue, resolution, school, dates, owner) |
| `pdf_generator.py` | Jinja2 (autoescape) + WeasyPrint → PDF; records document metadata |
| `sync.py` | `sync_document_with_ticket()`: the state machine (global asyncio lock) |
| `reconciler.py` | Periodic comparison of Zammad vs local documents; CLI backfill |
| `zammad_client.py` | httpx client with 30 s timeout and retries |
| `school_lookup.py` | School name + region → School ID from an xlsx workbook |
| `number_register.py` | Excel export of all numbers incl. deleted/missing |
| `audit_log.py`, `sync_log.py` | Audit trail; sync events and last-run state |
| `regenerate_all.py` | Maintenance script to re-render every PDF |

## 3. Data model (SQLite)

`documents` (one row per ticket): `ticket_id` PK, `ticket_number`, `year`, `seq`, `doc_number` UNIQUE,
school fields (`school_name`, `region`, `school_id`, `organization_id`), `date_of_request`,
`date_of_support_completion` (`DD-MM-YYYY`), `pdf_path`, `owner_login`, `support_giver_name`,
`detail_issue`, `resolution_method` (+ `_override` columns for manual edits), `signed_collected`,
`signed_file_path`, `signed_rejected_at`, `signed_reject_reason`, `ticket_open`, `reopened_at`,
`zammad_close_at`, `deleted_at` (tombstone), `ticket_created_at` (local time; NULL until synced/backfilled, filters then use `date_of_request`), `ministry_submitted_at`/`_by` (hard copy handed in; not reset on reopen; hidden from schools), `created_at`, `updated_at`.
`year_counters(year, last_seq)` drives numbering `MSF-<year>-<seq:05d>`.
`access_grants(login, role, can_toggle_signed, note, updated_at)`.
Audit and sync tables live in the same output directory (see `audit_log.py`, `sync_log.py`).
Schema creation and additive migrations run once per process in `_connect()`.

## 4. Workflows

### 4.1 Generate / sync (`sync.py`)
1. Fetch ticket. If a tombstoned document exists → do nothing.
2. Ticket **not closed** and document exists and not yet flagged open → `reset_for_rework(reopened=True)` (collected = 0, scan archived, text overrides dropped, `ticket_open = 1`).
3. Ticket **closed**:
   - document flagged open → keep edits/uploads, rebuild PDF (`ticket_reclosed`);
   - `zammad_close_at` differs from `last_close_at` without a seen reopen → reset first;
   - build context, render PDF in a worker thread, upsert metadata.
4. All outcomes are audited and logged to the sync log.

### 4.2 Form content (`ticket_to_form.py`)
Issue = first *Customer* article; resolution = last *internal Agent* article; completion date =
`last_close_at` (Zammad's `close_at` only records the first close); support giver = ticket owner;
school from the organisation and the lookup workbook. Manual overrides take precedence. Status is
always "Complete" because forms exist only for closed tickets.

### 4.3 Signed scan
Upload → validate type, magic bytes, size → archive previous scan → store as `signed/<doc>.<ext>` →
`Pending Review`. Reviewer **Accept** sets `signed_collected`; **Reject** archives the file and
stores a reason. Re-upload clears the rejection. Accepted documents must be **Undone** before a new upload.

### 4.4 Reconciler
Every `RECONCILE_INTERVAL_SECONDS`: list all tickets, decide per ticket whether sync is needed
(closed without document since `RECONCILE_SINCE`, closed again, reopened) and call the same sync
function. Errors are logged per ticket; a Zammad outage is recorded and retried next round.

## 5. HTTP API

All routes except `/health` and `/webhook/*` need a valid Zammad session. State-changing routes
require a same-origin `Origin`/`Referer`.

| Method & path | Who | Purpose |
|---------------|-----|---------|
| `GET /health` | anyone | liveness |
| `GET /` | signed in | search UI |
| `GET /whoami` | signed in | role and capability flags for the UI |
| `GET /documents/search` | signed in (schools scoped to own org) | filters: `doc_number`, `school_name`, `date`, `date_from`, `date_to` (DD-MM-YYYY or YYYY-MM-DD), `signed_collected`, `ministry_submitted`, `support_giver` (exact name), `created_from`, `created_to` (ticket creation day) |
| `GET /documents/export.xlsx?<same filters>` | signed in (schools: own org, no Ministry columns) | filtered list as Excel, up to 20 000 rows, audited; formula-injection safe |
| `GET /documents/support-givers` | signed in (schools: own org) | distinct names for the filter |
| `GET /documents/{n}/pdf[?download=true]` | school own org; staff view; download only owner/full | the PDF |
| `POST /documents/{n}/edit` | owner / full | override issue & resolution, regenerate PDF |
| `POST /documents/{n}/upload-signed` | own school / owner | multipart scan |
| `GET /documents/{n}/signed-file` | school own, owner, full, reviewer | the scan |
| `POST /documents/{n}/signed` | reviewer / full | Accept / Undo |
| `POST /documents/{n}/reject-signed` | reviewer / full | Reject with reason |
| `POST /documents/{n}/ministry` `{submitted}` | `MINISTRY_SUBMIT_LOGINS` | record / undo hand-in to the Ministry (requires Collected; 409 otherwise) |
| `POST /documents/{n}/sync` | owner / reviewer / full | manual sync |
| `DELETE /documents/{n}` | `DOCUMENT_DELETE_LOGINS` | soft delete |
| `GET /documents/signed-files/zip?doc_numbers=a,b` | reviewer / full | bulk ZIP |
| `GET /admin/access`, `POST /admin/access/set-role`, `/remove`, `/signed-toggle` | admin | manage roles |
| `GET /admin/audit` | admin | audit log |
| `GET /admin/sync-status`, `POST /admin/sync-now` | admin | reconciler status / run |
| `GET /admin/number-register.xlsx` | `NUMBER_REGISTER_LOGINS` | all numbers issued |
| `POST /webhook/ticket-closed` | Basic Auth or `X-Webhook-Secret` | Zammad notification (answers immediately, works in background with 3 retries) |
| `GET /tickets/{id}/form` | webhook credentials | on-demand PDF for testing (410 if deleted) |

Roles: **school** (Zammad Customer), **read_only**, **edit** (default for Agents), **full**;
reviewer = `can_toggle_signed`. `full` implies reviewer.

## 6. Performance design

- One-time schema init per process, WAL journal, indexes on school, date, owner and organisation.
- Identity cache (30 s) removes a Zammad round trip from most requests.
- Parallel article fetch; PDF rendering in threads so the event loop stays responsive.
- Known remaining costs: the reconciler lists all tickets every cycle (O(tickets)); substring
  `LIKE` searches scan the table (fine at thousands of rows). A future improvement is to ask Zammad
  only for tickets updated since the last run.

## 7. Testing

`pytest -q` runs registry and access-control tests against a temporary SQLite database; no Zammad,
network or PDF libraries are required. CI runs them on every push (`.github/workflows/tests.yml`).
Not yet covered: HTTP routes with a faked Zammad, and PDF rendering (needs WeasyPrint system libs).

## 8. Conventions

Read-only towards Zammad · never reuse numbers · never hard-delete documents or scans · keep long
Zammad timeouts · every state change is audited · secrets only in `.env`.
