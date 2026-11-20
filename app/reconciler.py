"""Safety net for missed Zammad webhooks.

Zammad drops a webhook for good after 5 failed deliveries, so a flaky
delivery path means a closed ticket can silently never get its document.
This compares Zammad's tickets with our documents on a timer and applies
whatever is missing (new document, reopen, re-close). Read-only towards
Zammad.

Backfill on purpose:  python -m app.reconciler --since 2026-10-01 [--dry-run]
"""
import argparse
import asyncio
import logging
from datetime import datetime

from app import sync_log
from app.config import settings
from app.doc_registry import get_document_row
from app.sync import sync_document_with_ticket
from app.ticket_to_form import _last_close
from app.zammad_client import zammad_client

log = logging.getLogger("zammad-pdf-app")


def _needs_sync(ticket: dict, doc: dict | None, since: str) -> str | None:
    """Why this ticket's document is out of date, or None if it is current."""
    if doc and doc["deleted_at"]:
        return None  # deleted on purpose by an authorised user
    closed = ticket.get("state") == "closed"
    if closed:
        if doc:
            if doc["ticket_open"]:
                return "closed again after reopen"
            if doc["zammad_close_at"] and doc["zammad_close_at"] != _last_close(ticket):
                return "closed again (close time changed)"
            return None
        if ticket.get("organization_id") and (_last_close(ticket) or "")[:10] >= since:
            return "closed, no document"
        return None
    if doc and not doc["ticket_open"]:
        return "reopened"
    return None


async def reconcile_once(source: str = "reconciler", since: str | None = None, dry_run: bool = False) -> dict:
    since = since or settings.reconcile_since
    summary = {
        "source": source, "since": since, "dry_run": dry_run,
        "started_at": datetime.now().isoformat(timespec="seconds"),
        "checked": 0, "synced": 0, "errors": 0, "pending": [], "error": None,
    }
    try:
        tickets = await zammad_client.list_all_tickets()
    except Exception as e:  # Zammad unreachable: report, try again next round
        summary["error"] = f"could not list tickets from Zammad: {e!r}"
        summary["finished_at"] = datetime.now().isoformat(timespec="seconds")
        if not dry_run:
            sync_log.set_state("last_reconcile", summary)
        return summary

    for t in tickets:
        summary["checked"] += 1
        reason = _needs_sync(t, get_document_row(t["id"]), since)
        if not reason:
            continue
        if dry_run:
            summary["pending"].append({"ticket_number": t.get("number"), "reason": reason})
            continue
        try:
            outcome = await sync_document_with_ticket(t["id"], "system:reconciler")
            sync_log.log_event(source, t["id"], outcome, t.get("number"))
            summary["synced"] += 1
        except Exception as e:
            sync_log.log_event(source, t["id"], "error", t.get("number"), repr(e))
            summary["errors"] += 1
            log.exception("reconcile of ticket %s failed", t.get("number"))

    summary["finished_at"] = datetime.now().isoformat(timespec="seconds")
    if not dry_run:
        sync_log.set_state("last_reconcile", summary)
    return summary


async def reconcile_loop() -> None:
    await asyncio.sleep(20)  # let the app finish starting
    while True:
        try:
            await reconcile_once("reconciler")
        except Exception:
            log.exception("reconcile loop iteration failed")
        await asyncio.sleep(max(60, settings.reconcile_interval_seconds))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", help="YYYY-MM-DD: also create documents for tickets closed from this date")
    ap.add_argument("--dry-run", action="store_true", help="only list what would change")
    a = ap.parse_args()
    r = asyncio.run(reconcile_once("manual-cli", since=a.since, dry_run=a.dry_run))
    for p in r["pending"]:
        print(f"would sync #{p['ticket_number']}: {p['reason']}")
    print({k: v for k, v in r.items() if k != "pending"})
