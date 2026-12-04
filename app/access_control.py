import os
import sqlite3
from datetime import datetime

from app.config import settings

_DB_PATH = os.path.join(settings.output_dir, "doc_numbers.sqlite3")

# Roles, in increasing privilege:
#   read_only - can see only their own tickets' documents, cannot edit them
#   edit       - can see and edit only their own tickets' documents (default
#                for any active Zammad Agent/Admin who has no explicit grant)
#   full       - can see and edit every document, company-wide
ROLES = ("read_only", "edit", "full")
DEFAULT_ROLE = "edit"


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
        CREATE TABLE IF NOT EXISTS access_grants (
            login TEXT PRIMARY KEY,
            role TEXT NOT NULL DEFAULT 'edit',
            can_toggle_signed INTEGER NOT NULL DEFAULT 0,
            note TEXT,
            updated_at TEXT NOT NULL
        )
        """
    )
    # Migrate a pre-existing full_access boolean column, if this DB was
    # created before roles existed.
    existing = {row["name"] for row in conn.execute("PRAGMA table_info(access_grants)")}
    if "full_access" in existing and "role" not in existing:
        conn.execute("ALTER TABLE access_grants ADD COLUMN role TEXT NOT NULL DEFAULT 'edit'")
        conn.execute("UPDATE access_grants SET role = 'full' WHERE full_access = 1")
    can_toggle_signed_is_new = "can_toggle_signed" not in existing
    if can_toggle_signed_is_new:
        conn.execute("ALTER TABLE access_grants ADD COLUMN can_toggle_signed INTEGER NOT NULL DEFAULT 0")

    # Seed from the .env bootstrap lists so the original admin(s) and
    # signed-toggle users configured before this UI existed are never locked
    # out. For a login with no row at all, this only ever runs once — after
    # an admin changes something via the panel, later restarts leave it
    # alone. can_toggle_signed is handled separately: since it's a new
    # column, an already-existing login row can't yet reflect a deliberate
    # admin choice for it, so the first restart after this column appears
    # backfills it for every login in the seed list, existing row or not.
    already_present = {row["login"] for row in conn.execute("SELECT login FROM access_grants")}
    seed: dict[str, dict] = {}
    for login in settings.full_access_logins.split(","):
        login = login.strip().lower()
        if login and login not in already_present:
            seed.setdefault(login, {})["role"] = "full"
    for login in settings.signed_toggle_logins.split(","):
        login = login.strip().lower()
        if login and login not in already_present:
            seed.setdefault(login, {})["can_toggle_signed"] = 1

    now = datetime.now().isoformat()
    for login, fields in seed.items():
        conn.execute(
            "INSERT INTO access_grants(login, role, can_toggle_signed, updated_at) "
            "VALUES (?, ?, ?, ?)",
            (login, fields.get("role", DEFAULT_ROLE), fields.get("can_toggle_signed", 0), now),
        )

    if can_toggle_signed_is_new:
        for login in settings.signed_toggle_logins.split(","):
            login = login.strip().lower()
            if login and login in already_present:
                conn.execute(
                    "UPDATE access_grants SET can_toggle_signed = 1, updated_at = ? WHERE login = ?",
                    (now, login),
                )
    conn.commit()
    _schema_ready = True
    return conn


def is_protected(login: str) -> bool:
    """The bootstrap superadmin(s) from FULL_ACCESS_LOGINS in .env can never
    be demoted or removed through the admin UI/API, even by another full-
    access user — only editing .env and redeploying can change this."""
    protected = {
        s.strip().lower() for s in settings.full_access_logins.split(",") if s.strip()
    }
    return login.strip().lower() in protected


def can_delete_documents(login: str) -> bool:
    """Deleting a document is its own privilege, fixed to DOCUMENT_DELETE_LOGINS
    (not role-based, not editable via the admin UI)."""
    allowed = {s.strip().lower() for s in settings.document_delete_logins.split(",") if s.strip()}
    return login.strip().lower() in allowed


def can_view_register(login: str) -> bool:
    """The document-number register is private to NUMBER_REGISTER_LOGINS."""
    allowed = {s.strip().lower() for s in settings.number_register_logins.split(",") if s.strip()}
    return login.strip().lower() in allowed


def can_mark_ministry(login: str) -> bool:
    """Marking a hard copy as submitted to the Ministry is private to
    MINISTRY_SUBMIT_LOGINS (env-only)."""
    allowed = {s.strip().lower() for s in settings.ministry_submit_logins.split(",") if s.strip()}
    return login.strip().lower() in allowed


def get_role(login: str) -> str:
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT role FROM access_grants WHERE login = ?",
            (login.strip().lower(),),
        ).fetchone()
        return row["role"] if row and row["role"] in ROLES else DEFAULT_ROLE
    finally:
        conn.close()


def set_role(login: str, role: str, note: str = "") -> None:
    if role not in ROLES:
        raise ValueError(f"invalid role {role!r}, must be one of {ROLES}")
    if is_protected(login) and role != "full":
        raise ValueError(f"{login} is a protected superadmin account and cannot be demoted")
    conn = _connect()
    try:
        with conn:
            conn.execute(
                """
                INSERT INTO access_grants(login, role, note, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(login) DO UPDATE SET role = ?, note = ?, updated_at = ?
                """,
                (
                    login.strip().lower(),
                    role,
                    note,
                    datetime.now().isoformat(),
                    role,
                    note,
                    datetime.now().isoformat(),
                ),
            )
    finally:
        conn.close()


def can_toggle_signed(login: str) -> bool:
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT can_toggle_signed FROM access_grants WHERE login = ?",
            (login.strip().lower(),),
        ).fetchone()
        return bool(row and row["can_toggle_signed"])
    finally:
        conn.close()


def set_can_toggle_signed(login: str, allowed: bool) -> None:
    conn = _connect()
    try:
        with conn:
            conn.execute(
                """
                INSERT INTO access_grants(login, can_toggle_signed, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(login) DO UPDATE SET can_toggle_signed = ?, updated_at = ?
                """,
                (
                    login.strip().lower(),
                    1 if allowed else 0,
                    datetime.now().isoformat(),
                    1 if allowed else 0,
                    datetime.now().isoformat(),
                ),
            )
    finally:
        conn.close()


def remove_grant(login: str) -> None:
    """Drops the explicit grant, falling back to the default 'edit' role."""
    if is_protected(login):
        raise ValueError(f"{login} is a protected superadmin account and cannot be removed")
    conn = _connect()
    try:
        with conn:
            conn.execute("DELETE FROM access_grants WHERE login = ?", (login.strip().lower(),))
    finally:
        conn.close()


def list_access() -> list[dict]:
    conn = _connect()
    try:
        order = "CASE role WHEN 'full' THEN 0 WHEN 'edit' THEN 1 ELSE 2 END"
        rows = conn.execute(
            f"SELECT login, role, can_toggle_signed, note, updated_at "
            f"FROM access_grants ORDER BY {order}, login"
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()
