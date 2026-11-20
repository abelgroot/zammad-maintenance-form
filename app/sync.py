import asyncio
import logging

from app import audit_log
from app.doc_registry import get_document_row, reset_for_rework
from app.pdf_generator import render_pdf
from app.ticket_to_form import _last_close, build_form_context
from app.zammad_client import zammad_client

log = logging.getLogger("zammad-pdf-app")

# The webhook, the reconciler and manual syncs can all touch the same ticket;
# one at a time keeps document numbering and PDF writes simple.
_lock = asyncio.Lock()


async def sync_document_with_ticket(ticket_id: int, actor: str) -> str:
    """Brings a ticket's document in line with the ticket's current Zammad
    state. Returns 'generated', 'reopened' or 'unchanged'.

    - Ticket not closed but has a document: it was reopened, so the old
      collected status, signed scan and manual text edits are stale and reset.
    - Ticket closed: (re)generate the PDF from the current issue/resolution.
      After a seen reopen, edits/uploads made meanwhile are kept. If the
      close time differs from what the PDF was built from but no reopen was
      seen, reset first so stale edits/collected status can't survive."""
    async with _lock:
        ticket = await zammad_client.get_ticket(ticket_id)
        doc = get_document_row(ticket_id)

        if doc and doc["deleted_at"]:
            return "unchanged"  # deleted by a full-access user (e.g. duplicate ticket)

        if ticket.get("state") != "closed":
            if doc and not doc["ticket_open"]:
                reset_for_rework(ticket_id, reopened=True)
                audit_log.log(
                    actor,
                    "ticket_reopened",
                    target=doc["doc_number"],
                    details=f"ticket #{ticket.get('number')} is {ticket.get('state')}; collected status reset",
                )
                return "reopened"
            return "unchanged"

        if doc and doc["ticket_open"]:
            # Closed again after a reopen: keep whatever the support giver edited
            # and the school uploaded while it was open; only the PDF is rebuilt.
            audit_log.log(
                actor,
                "ticket_reclosed",
                target=doc["doc_number"],
                details="document regenerated from updated ticket",
            )
        elif doc and doc["zammad_close_at"] and doc["zammad_close_at"] != _last_close(ticket):
            # Close time changed without us seeing the reopen (missed webhook):
            # nothing was edited for the new round, so start clean.
            reset_for_rework(ticket_id, reopened=False)
            audit_log.log(
                actor,
                "ticket_reclosed",
                target=doc["doc_number"],
                details="reopen was missed; document regenerated and collected status reset",
            )

        ctx = await build_form_context(ticket_id, ticket=ticket)
        pdf_path = await asyncio.to_thread(render_pdf, ctx)
        log.info("generated %s", pdf_path)
        if not doc or doc["zammad_close_at"] is None:
            audit_log.log(
                actor,
                "generate_document",
                target=ctx.doc_number,
                details=f"ticket #{ctx.ticket_number} closed",
            )
        return "generated"
