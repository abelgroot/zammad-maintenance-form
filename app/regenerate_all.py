"""One-off: rebuild the PDF of every existing (non-deleted) document so older
ones pick up template/text fixes (e.g. resolution status "Pending" -> "Complete").

Keeps each document's number, manual edits, signed scan and collected status;
only the PDF is re-rendered from the ticket's current Zammad data. Tickets that
are currently reopened are skipped (they regenerate when closed again).
Read-only towards Zammad.

Run inside the container:  docker exec zammad-pdf-app python -m app.regenerate_all
"""
import asyncio

from app.doc_registry import search_documents
from app.pdf_generator import render_pdf
from app.ticket_to_form import build_form_context


async def main() -> None:
    docs = search_documents(limit=100000)
    done = skipped = failed = 0
    for doc in docs:
        label = f"{doc['doc_number']} (ticket #{doc['ticket_number']})"
        if doc.get("ticket_open"):
            print(f"skip   {label}: reopened")
            skipped += 1
            continue
        try:
            render_pdf(await build_form_context(doc["ticket_id"]))
            print(f"ok     {label}")
            done += 1
        except Exception as e:  # keep going; report at the end
            print(f"FAILED {label}: {e!r}")
            failed += 1
    print(f"\nregenerated={done} skipped={skipped} failed={failed}")


if __name__ == "__main__":
    asyncio.run(main())
