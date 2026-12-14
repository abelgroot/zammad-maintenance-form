import os
import sqlite3
from datetime import datetime

from app.config import settings

_DB_PATH = os.path.join(settings.output_dir, "doc_numbers.sqlite3")

_NEW_COLUMNS = {
    "owner_login": "TEXT",
    "support_giver_name": "TEXT",
    "detail_issue": "TEXT",
    "resolution_method": "TEXT",
    "detail_issue_override": "TEXT",
    "resolution_method_override": "TEXT",
    "signed_collected": "INTEGER NOT NULL DEFAULT 0",
    "organization_id": "INTEGER",
    "signed_file_path": "TEXT",
    # 1 while the Zammad ticket has been reopened after its document was
    # generated; the stored PDF/collected status are then stale.
    "ticket_open": "INTEGER NOT NULL DEFAULT 0",
    "reopened_at": "TEXT",
    # Zammad's raw close_at when the PDF was last generated, used to spot a
    # re-close even if the reopen webhook was missed.
    "zammad_close_at": "TEXT",
    # Set when a full-access user deletes the document (e.g. a duplicate
    # ticket). The row stays as a tombstone so the number is never reused and
    # a later Zammad webhook for the same ticket doesn't recreate it.
    "deleted_at": "TEXT",
    # Set when a reviewer rejects an uploaded signed copy; cleared by the
    # next upload. The school sees the reason and uploads a corrected scan.
    "signed_rejected_at": "TEXT",
    "signed_reject_reason": "TEXT",
    # When/by whom the signed hard copy was handed in to the Ministry office.
    # A physical fact, so a ticket reopen does not clear it.
    "ministry_submitted_at": "TEXT",
    "ministry_submitted_by": "TEXT",
    # Ticket creation time in local time (YYYY-MM-DDTHH:MM:SS); NULL until first sync/backfill.
    "ticket_created_at": "TEXT",
}


_schema_ready = False


def _connect() -> sqlite3.Connection:
    """Opens a connection. Schema creation/migration/seeding runs once per
    process, not on every call (the reconciler opens one per ticket)."""
    global _schema_ready
    os.makedirs(settings.output_dir, exist_ok=True)
    conn = sqlite3.connect(_DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    if _schema_ready:
        return conn
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS documents (
            ticket_id INTEGER PRIMARY KEY,
            ticket_number TEXT NOT NULL,
            year INTEGER NOT NULL,
            seq INTEGER NOT NULL,
            doc_number TEXT NOT NULL UNIQUE,
            school_name TEXT,
            region TEXT,
            school_id TEXT,
            date_of_request TEXT,
            date_of_support_completion TEXT,
            pdf_path TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS year_counters (
            year INTEGER PRIMARY KEY,
            last_seq INTEGER NOT NULL
        )
        """
    )
    # Additive migration for databases created before these columns existed.
    existing = {row["name"] for row in conn.execute("PRAGMA table_info(documents)")}
    for name, coltype in _NEW_COLUMNS.items():
        if name not in existing:
            conn.execute(f"ALTER TABLE documents ADD COLUMN {name} {coltype}")

    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_documents_school ON documents(school_name)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_documents_date ON documents(date_of_support_completion)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_documents_owner ON documents(owner_login)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_documents_org ON documents(organization_id)"
    )
    _schema_ready = True
    return conn


def get_or_create_doc_number(ticket_id: int, ticket_number: str, as_of: datetime | None = None) -> str:
    """Returns this ticket's document number, creating one on first call and
    returning the same number on every later call (regenerating a PDF for
    an already-numbered ticket never advances the sequence). Different
    tickets always get different numbers, even for the same school on the
    same day.
    """
    as_of = as_of or datetime.now()
    year = as_of.year

    conn = _connect()
    try:
        with conn:
            row = conn.execute(
                "SELECT doc_number FROM documents WHERE ticket_id = ?",
                (ticket_id,),
            ).fetchone()
            if row:
                return row["doc_number"]

            conn.execute(
                "INSERT INTO year_counters(year, last_seq) VALUES (?, 0) "
                "ON CONFLICT(year) DO NOTHING",
                (year,),
            )
            conn.execute(
                "UPDATE year_counters SET last_seq = last_seq + 1 WHERE year = ?",
                (year,),
            )
            seq = conn.execute(
                "SELECT last_seq FROM year_counters WHERE year = ?", (year,)
            ).fetchone()[0]

            doc_number = f"MSF-{year}-{seq:05d}"
            now = as_of.isoformat()
            conn.execute(
                "INSERT INTO documents(ticket_id, ticket_number, year, seq, "
                "doc_number, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (ticket_id, ticket_number, year, seq, doc_number, now, now),
            )
            return doc_number
    finally:
        conn.close()


def get_overrides(ticket_id: int) -> dict:
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT detail_issue_override, resolution_method_override "
            "FROM documents WHERE ticket_id = ?",
            (ticket_id,),
        ).fetchone()
        if not row:
            return {}
        return {
            "detail_issue": row["detail_issue_override"],
            "resolution_method": row["resolution_method_override"],
        }
    finally:
        conn.close()


def set_overrides(ticket_id: int, detail_issue: str, resolution_method: str) -> None:
    conn = _connect()
    try:
        with conn:
            conn.execute(
                """
                UPDATE documents
                SET detail_issue_override = ?, resolution_method_override = ?,
                    detail_issue = ?, resolution_method = ?,
                    updated_at = ?
                WHERE ticket_id = ?
                """,
                (
                    detail_issue,
                    resolution_method,
                    detail_issue,
                    resolution_method,
                    datetime.now().isoformat(),
                    ticket_id,
                ),
            )
    finally:
        conn.close()


def set_ministry_submitted(ticket_id: int, submitted: bool, by: str) -> None:
    now = datetime.now().isoformat(timespec="seconds")
    conn = _connect()
    try:
        with conn:
            conn.execute(
                "UPDATE documents SET ministry_submitted_at = ?, ministry_submitted_by = ?, updated_at = ? "
                "WHERE ticket_id = ?",
                (now if submitted else None, by if submitted else None, now, ticket_id),
            )
    finally:
        conn.close()


def set_signed_collected(ticket_id: int, collected: bool) -> None:
    """The 'Accept' action (or its undo): only a designated staff member
    (can_toggle_signed) flips this after reviewing an uploaded scan — or,
    for a document with no upload at all, as a manual fallback (e.g. the
    school mailed in the physical paper instead). This is what actually
    counts as 'Collected', not the upload by itself."""
    conn = _connect()
    try:
        with conn:
            conn.execute(
                "UPDATE documents SET signed_collected = ?, updated_at = ? WHERE ticket_id = ?",
                (1 if collected else 0, datetime.now().isoformat(), ticket_id),
            )
    finally:
        conn.close()


def _archive_signed(path: str | None, tag: str) -> None:
    """Keeps a replaced/rejected scan next to the original instead of deleting it."""
    if path and os.path.exists(path):
        base, ext = os.path.splitext(path)
        os.replace(path, f"{base}_{tag}_{datetime.now().strftime('%Y%m%d%H%M%S')}{ext}")


def set_signed_file(ticket_id: int, signed_file_path: str) -> None:
    """Records an uploaded scanned copy. A re-upload replaces the previous
    scan (archived, not deleted) and clears any earlier rejection, so the
    latest file is the one awaiting review. This alone does NOT mark the
    document collected — a designated reviewer must Accept it."""
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT signed_file_path FROM documents WHERE ticket_id = ?", (ticket_id,)
        ).fetchone()
        old = row["signed_file_path"] if row else None
        if old and old != signed_file_path:
            _archive_signed(old, "superseded")
        with conn:
            conn.execute(
                "UPDATE documents SET signed_file_path = ?, signed_collected = 0, "
                "signed_rejected_at = NULL, signed_reject_reason = NULL, updated_at = ? "
                "WHERE ticket_id = ?",
                (signed_file_path, datetime.now().isoformat(), ticket_id),
            )
    finally:
        conn.close()


def reject_signed_file(ticket_id: int, reason: str) -> None:
    """Reviewer rejects the uploaded scan: it is archived, the document goes
    back to 'Not collected' with the rejection reason shown for re-upload."""
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT signed_file_path FROM documents WHERE ticket_id = ?", (ticket_id,)
        ).fetchone()
        if not row:
            return
        _archive_signed(row["signed_file_path"], "rejected")
        now = datetime.now().isoformat()
        with conn:
            conn.execute(
                "UPDATE documents SET signed_file_path = NULL, signed_collected = 0, "
                "signed_rejected_at = ?, signed_reject_reason = ?, updated_at = ? "
                "WHERE ticket_id = ?",
                (now, reason, now, ticket_id),
            )
    finally:
        conn.close()


def get_document_row(ticket_id: int) -> dict | None:
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT ticket_id, doc_number, signed_collected, signed_file_path, "
            "ticket_open, zammad_close_at, deleted_at FROM documents WHERE ticket_id = ?",
            (ticket_id,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def delete_document(ticket_id: int) -> None:
    """Soft-deletes a document: hides it from search/serving and moves its
    PDF and signed scan into <output_dir>/deleted/ (recoverable by hand)."""
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT pdf_path, signed_file_path FROM documents WHERE ticket_id = ?",
            (ticket_id,),
        ).fetchone()
        if not row:
            return
        now = datetime.now()
        trash = os.path.join(settings.output_dir, "deleted")
        os.makedirs(trash, exist_ok=True)
        for path in (row["pdf_path"], row["signed_file_path"]):
            if path and os.path.exists(path):
                base, ext = os.path.splitext(os.path.basename(path))
                os.replace(path, os.path.join(trash, f"{base}_deleted_{now.strftime('%Y%m%d%H%M%S')}{ext}"))
        with conn:
            conn.execute(
                """
                UPDATE documents
                SET deleted_at = ?, pdf_path = NULL, signed_file_path = NULL,
                    signed_collected = 0, updated_at = ?
                WHERE ticket_id = ?
                """,
                (now.isoformat(), now.isoformat(), ticket_id),
            )
    finally:
        conn.close()


def reset_for_rework(ticket_id: int, reopened: bool) -> None:
    """A ticket was reopened (reopened=True) or re-closed after having been
    closed before (reopened=False): everything tied to the old resolution is
    stale, so the document goes back to 'Not collected' with its manual text
    edits dropped. The old signed scan is archived next to the original, not
    deleted. Regenerating the PDF on the next close picks up the new
    issue/resolution text and completion date."""
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT signed_file_path FROM documents WHERE ticket_id = ?", (ticket_id,)
        ).fetchone()
        if not row:
            return
        now = datetime.now()
        path = row["signed_file_path"]
        if path and os.path.exists(path):
            base, ext = os.path.splitext(path)
            os.replace(path, f"{base}_superseded_{now.strftime('%Y%m%d%H%M%S')}{ext}")
        with conn:
            conn.execute(
                """
                UPDATE documents
                SET signed_collected = 0, signed_file_path = NULL,
                    signed_rejected_at = NULL, signed_reject_reason = NULL,
                    detail_issue_override = NULL, resolution_method_override = NULL,
                    ticket_open = ?, reopened_at = COALESCE(?, reopened_at),
                    updated_at = ?
                WHERE ticket_id = ?
                """,
                (
                    1 if reopened else 0,
                    now.isoformat() if reopened else None,
                    now.isoformat(),
                    ticket_id,
                ),
            )
    finally:
        conn.close()


def record_document(
    ticket_id: int,
    school_name: str,
    region: str,
    school_id: str | None,
    date_of_request: str,
    date_of_support_completion: str,
    pdf_path: str,
    owner_login: str | None,
    support_giver_name: str,
    detail_issue: str,
    resolution_method: str,
    organization_id: int | None,
    zammad_close_at: str | None = None,
    ticket_created_at: str | None = None,
) -> None:
    """Upserts the searchable metadata for a ticket's generated document.
    Call after get_or_create_doc_number + render_pdf so every generated
    PDF is indexed for search, even on regeneration. detail_issue/
    resolution_method are the EFFECTIVE (post-override) text shown on the
    PDF, kept here so the search UI can display/edit them without
    re-deriving from Zammad or parsing the PDF. organization_id is the
    Zammad organization (school) this ticket belongs to, used to scope
    what a school's own customer login can see.
    """
    conn = _connect()
    try:
        with conn:
            conn.execute(
                """
                UPDATE documents
                SET school_name = ?, region = ?, school_id = ?,
                    date_of_request = ?, date_of_support_completion = ?,
                    pdf_path = ?, owner_login = ?, support_giver_name = ?,
                    detail_issue = ?, resolution_method = ?, organization_id = ?,
                    ticket_open = 0, zammad_close_at = ?, updated_at = ?,
                    ticket_created_at = COALESCE(?, ticket_created_at)
                WHERE ticket_id = ?
                """,
                (
                    school_name,
                    region,
                    school_id,
                    date_of_request,
                    date_of_support_completion,
                    pdf_path,
                    owner_login,
                    support_giver_name,
                    detail_issue,
                    resolution_method,
                    organization_id,
                    zammad_close_at,
                    datetime.now().isoformat(),
                    ticket_created_at,
                    ticket_id,
                ),
            )
    finally:
        conn.close()


# Completion dates are stored DD-MM-YYYY, which does not sort as text, so range
# filters compare on a YYYYMMDD rearrangement instead.
_SORTABLE_DATE = (
    "(substr(date_of_support_completion,7,4)||substr(date_of_support_completion,4,2)"
    "||substr(date_of_support_completion,1,2))"
)


# Ticket creation day as YYYY-MM-DD. Falls back to the stored request date
# (DD-MM-YYYY) for documents whose creation time has not been backfilled yet.
_CREATED_DAY = (
    "COALESCE(substr(ticket_created_at,1,10), "
    "substr(date_of_request,7,4)||'-'||substr(date_of_request,4,2)||'-'||substr(date_of_request,1,2))"
)


def _iso_day(value: str) -> str:
    """DD-MM-YYYY or YYYY-MM-DD -> YYYY-MM-DD."""
    v = value.strip()
    if len(v) == 10 and v[4] == "-":
        return v
    return f"{v[6:10]}-{v[3:5]}-{v[0:2]}"


def _sortable(value: str) -> str:
    """DD-MM-YYYY or YYYY-MM-DD -> YYYYMMDD."""
    v = value.strip()
    if len(v) == 10 and v[4] == "-":
        return v[0:4] + v[5:7] + v[8:10]
    return v[6:10] + v[3:5] + v[0:2]


def _like(value: str) -> str:
    return value.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def list_support_givers(organization_id: int | None = None) -> list[str]:
    """Distinct support-giver names on live documents, for the filter list.
    `organization_id` scopes it to one school's documents."""
    conn = _connect()
    try:
        sql = ("SELECT DISTINCT support_giver_name FROM documents WHERE deleted_at IS NULL "
               "AND support_giver_name IS NOT NULL AND support_giver_name != ''")
        params: list = []
        if organization_id is not None:
            sql += " AND organization_id = ?"
            params.append(organization_id)
        return [r[0] for r in conn.execute(sql + " ORDER BY support_giver_name COLLATE NOCASE", params)]
    finally:
        conn.close()


def search_documents(
    doc_number: str | None = None,
    school_name: str | None = None,
    date: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    owner_login: str | None = None,
    organization_id: int | None = None,
    signed_collected: bool | None = None,
    ministry_submitted: bool | None = None,
    support_giver: str | None = None,
    created_from: str | None = None,
    created_to: str | None = None,
    exact: bool = False,
    limit: int = 100,
) -> list[dict]:
    """Searches indexed documents. `date`/`date_from`/`date_to` match against
    date_of_support_completion, formatted DD-MM-YYYY as stored by the form.
    `owner_login`, when given, restricts results to that agent's own tickets;
    `organization_id`, when given, restricts to that school's own tickets —
    callers use these to enforce visibility scoping, not as free filters.
    """
    conn = _connect()
    try:
        clauses = ["deleted_at IS NULL"]
        params: list = []

        if doc_number:
            if exact:
                clauses.append("doc_number = ?")
                params.append(doc_number.strip())
            else:
                clauses.append("doc_number LIKE ? ESCAPE '\\'")
                params.append(f"%{_like(doc_number)}%")
        if school_name:
            clauses.append("school_name LIKE ? ESCAPE '\\'")
            params.append(f"%{_like(school_name)}%")
        if date:
            clauses.append("date_of_support_completion = ?")
            params.append(date.strip())
        if date_from:
            clauses.append(f"{_SORTABLE_DATE} >= ?")
            params.append(_sortable(date_from))
        if date_to:
            clauses.append(f"{_SORTABLE_DATE} <= ?")
            params.append(_sortable(date_to))
        if owner_login:
            clauses.append("owner_login = ?")
            params.append(owner_login)
        if organization_id is not None:
            clauses.append("organization_id = ?")
            params.append(organization_id)
        if signed_collected is not None:
            clauses.append("signed_collected = ?")
            params.append(1 if signed_collected else 0)
        if created_from:
            clauses.append(f"{_CREATED_DAY} >= ?")
            params.append(_iso_day(created_from))
        if created_to:
            clauses.append(f"{_CREATED_DAY} <= ?")
            params.append(_iso_day(created_to))
        if support_giver:
            clauses.append("support_giver_name = ?")
            params.append(support_giver.strip())
        if ministry_submitted is not None:
            clauses.append("ministry_submitted_at IS NOT NULL" if ministry_submitted else "ministry_submitted_at IS NULL")

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = conn.execute(
            f"""
            SELECT ticket_id, ticket_number, doc_number, school_name, region,
                   school_id, date_of_request, date_of_support_completion,
                   pdf_path, owner_login, support_giver_name, organization_id,
                   detail_issue, resolution_method, signed_collected,
                   signed_file_path, ticket_open, created_at,
                   signed_rejected_at, signed_reject_reason,
                   ministry_submitted_at, ministry_submitted_by, ticket_created_at
            FROM documents
            {where}
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (*params, limit),
        ).fetchall()
        results = []
        for r in rows:
            d = dict(r)
            # signed_file_path is kept for internal callers (serving the
            # file); has_signed_file is what the HTTP layer should expose
            # to clients instead — never the raw filesystem path.
            d["has_signed_file"] = bool(d["signed_file_path"])
            results.append(d)
        return results
    finally:
        conn.close()
