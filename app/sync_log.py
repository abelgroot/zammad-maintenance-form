import json
import os
import sqlite3
from datetime import datetime

from app.config import settings

_DB_PATH = os.path.join(settings.output_dir, "doc_numbers.sqlite3")
_KEEP = 1000


def _connect() -> sqlite3.Connection:
    os.makedirs(settings.output_dir, exist_ok=True)
    conn = sqlite3.connect(_DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sync_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            source TEXT NOT NULL,
            ticket_id INTEGER,
            ticket_number TEXT,
            outcome TEXT NOT NULL,
            error TEXT
        )
        """
    )
    conn.execute("CREATE TABLE IF NOT EXISTS sync_state (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    return conn


def log_event(source: str, ticket_id: int | None, outcome: str, ticket_number: str | None = None, error: str | None = None) -> None:
    """One row per document-sync attempt (webhook / reconciler / manual)."""
    conn = _connect()
    try:
        with conn:
            conn.execute(
                "INSERT INTO sync_events(timestamp, source, ticket_id, ticket_number, outcome, error) VALUES (?,?,?,?,?,?)",
                (datetime.now().isoformat(), source, ticket_id, ticket_number, outcome, error),
            )
            conn.execute(
                "DELETE FROM sync_events WHERE id <= (SELECT MAX(id) FROM sync_events) - ?", (_KEEP,)
            )
    finally:
        conn.close()


def recent_events(limit: int = 50) -> list[dict]:
    conn = _connect()
    try:
        rows = conn.execute("SELECT * FROM sync_events ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def set_state(key: str, value: dict) -> None:
    conn = _connect()
    try:
        with conn:
            conn.execute(
                "INSERT INTO sync_state(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = ?",
                (key, json.dumps(value), json.dumps(value)),
            )
    finally:
        conn.close()


def get_state(key: str) -> dict | None:
    conn = _connect()
    try:
        row = conn.execute("SELECT value FROM sync_state WHERE key = ?", (key,)).fetchone()
        return json.loads(row["value"]) if row else None
    finally:
        conn.close()
