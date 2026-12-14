"""One-off / repeatable: fills `ticket_created_at` for documents that don't have it yet,
from the ticket's created_at in Zammad. Read-only towards Zammad; touches only that column.

Run inside the container:  docker exec zammad-pdf-app python -m app.backfill_created [--dry-run]
"""
import argparse
import asyncio

from app.doc_registry import _connect
from app.ticket_to_form import local_iso
from app.zammad_client import zammad_client


async def main(dry_run: bool) -> None:
    conn = _connect()
    try:
        todo = [r["ticket_id"] for r in conn.execute(
            "SELECT ticket_id FROM documents WHERE ticket_created_at IS NULL ORDER BY ticket_id")]
        done = failed = 0
        for tid in todo:
            try:
                ticket = await zammad_client.get_ticket(tid)
                created = local_iso(ticket.get("created_at"))
                if not created:
                    raise ValueError("ticket has no created_at")
                print(f"{'would set' if dry_run else 'set'} ticket {tid}: {created}")
                if not dry_run:
                    with conn:
                        conn.execute("UPDATE documents SET ticket_created_at = ? WHERE ticket_id = ?", (created, tid))
                done += 1
            except Exception as e:  # keep going
                print(f"FAILED ticket {tid}: {e!r}")
                failed += 1
        print(f"\nupdated={done} failed={failed} (of {len(todo)} without a creation time)")
    finally:
        conn.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    asyncio.run(main(ap.parse_args().dry_run))
