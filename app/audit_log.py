import os
import sqlite3
from datetime import datetime

from app.config import settings

_DB_PATH = os.path.join(settings.output_dir, "doc_numbers.sqlite3")


def _connect() -> sqlite3.Connection:
    os.makedirs(settings.output_dir, exist_ok=True)
    conn = sqlite3.connect(_DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            actor TEXT NOT NULL,
            action TEXT NOT NULL,
            target TEXT,
            details TEXT
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_target ON audit_log(target)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_actor ON audit_log(actor)")
    return conn


def log(actor: str, action: str, target: str | None = None, details: str = "") -> None:
    """Records one audit entry. `actor` is the Zammad login who performed the
    action (or "system:webhook" for the automated Zammad trigger), `action`
    is a short fixed code (e.g. "edit_document", "set_signed_collected",
    "set_access_role"), `target` is usually a doc_number, `details` is a
    free-text human-readable summary of what changed (e.g. old -> new)."""
    conn = _connect()
    try:
        with conn:
            conn.execute(
                "INSERT INTO audit_log(timestamp, actor, action, target, details) "
                "VALUES (?, ?, ?, ?, ?)",
                (datetime.now().isoformat(), actor, action, target, details),
            )
    finally:
        conn.close()


def search(
    actor: str | None = None,
    target: str | None = None,
    action: str | None = None,
    limit: int = 200,
) -> list[dict]:
    conn = _connect()
    try:
        clauses = []
        params: list = []
        if actor:
            clauses.append("actor LIKE ?")
            params.append(f"%{actor.strip()}%")
        if target:
            clauses.append("target LIKE ?")
            params.append(f"%{target.strip()}%")
        if action:
            clauses.append("action = ?")
            params.append(action.strip())
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = conn.execute(
            f"""
            SELECT id, timestamp, actor, action, target, details
            FROM audit_log
            {where}
            ORDER BY id DESC
            LIMIT ?
            """,
            (*params, limit),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()
