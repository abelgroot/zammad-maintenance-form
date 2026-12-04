"""Document number register: every MSF number ever issued, in sequence, with
its status (Active / Deleted / Missing) so gaps are always explainable.

Deleting a document keeps its number reserved (the row stays as a tombstone),
and the audit log says who deleted it and when. A 'Missing' number is one the
counter issued but that has no row at all (should not happen in normal use)."""
import io
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from app import audit_log
from app.excel_export import safe_cell
from app.doc_registry import _connect

COLUMNS = [
    "Document No.", "Year", "Seq", "Status", "Ticket #", "School", "School ID", "Region",
    "Support giver", "Date of request", "Support completed", "Issue (summary)",
    "Created", "Collected", "Deleted at", "Deleted by", "Delete note",
]
WIDTHS = [18, 7, 6, 10, 10, 34, 12, 18, 22, 14, 16, 46, 19, 10, 19, 36, 50]
_FILL = {"Active": "E3F3E8", "Deleted": "FDECEA", "Missing": "FFF4CC"}


def _ts(value: str | None) -> str:
    return (value or "")[:19].replace("T", " ")


def build_register() -> tuple[list[list], dict]:
    conn = _connect()
    try:
        docs = [dict(r) for r in conn.execute(
            "SELECT ticket_number, year, seq, doc_number, school_name, school_id, region, "
            "support_giver_name, date_of_request, date_of_support_completion, detail_issue, "
            "created_at, signed_collected, deleted_at FROM documents ORDER BY year, seq")]
        counters = {r["year"]: r["last_seq"] for r in conn.execute("SELECT year, last_seq FROM year_counters")}
    finally:
        conn.close()

    deletions: dict[str, dict] = {}
    for e in audit_log.search(action="delete_document", limit=100000):  # newest first
        deletions.setdefault(e["target"], e)

    by_key = {(d["year"], d["seq"]): d for d in docs}
    years = sorted({d["year"] for d in docs} | set(counters))
    rows: list[list] = []
    summary = {"issued": 0, "active": 0, "deleted": 0, "missing": 0, "collected": 0}
    for y in years:
        top = max([counters.get(y, 0)] + [d["seq"] for d in docs if d["year"] == y])
        for n in range(1, top + 1):
            summary["issued"] += 1
            d = by_key.get((y, n))
            if not d:
                summary["missing"] += 1
                rows.append([f"MSF-{y}-{n:05d}", y, n, "Missing"] + [""] * 12
                            + ["Number was issued but has no record (for example after a data reset)"])
                continue
            deleted = bool(d["deleted_at"])
            summary["deleted" if deleted else "active"] += 1
            if d["signed_collected"] and not deleted:
                summary["collected"] += 1
            e = deletions.get(d["doc_number"]) if deleted else None
            issue = " ".join((d["detail_issue"] or "").split())
            rows.append([
                d["doc_number"], y, n, "Deleted" if deleted else "Active", d["ticket_number"],
                d["school_name"] or "", d["school_id"] or "", d["region"] or "",
                d["support_giver_name"] or "", d["date_of_request"] or "",
                d["date_of_support_completion"] or "",
                issue[:140] + ("…" if len(issue) > 140 else ""),
                _ts(d["created_at"]),
                "" if deleted else ("Yes" if d["signed_collected"] else "No"),
                _ts(d["deleted_at"]),
                (e or {}).get("actor", ""), (e or {}).get("details", ""),
            ])
    return rows, summary


def make_xlsx() -> bytes:
    rows, summary = build_register()
    wb = Workbook()
    ws = wb.active
    ws.title = "Register"
    ws.append(COLUMNS)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="12305C")
        c.alignment = Alignment(vertical="center", wrap_text=True)
    for r in rows:
        ws.append([safe_cell(v) for v in r])
        fill = PatternFill("solid", fgColor=_FILL[r[3]])
        for c in ws[ws.max_row]:
            c.fill = fill
    for i, w in enumerate(WIDTHS, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions

    s = wb.create_sheet("Summary", 0)
    s.append(["Document number register"])
    s["A1"].font = Font(bold=True, size=14)
    s.append([f"Generated {datetime.now().strftime('%Y-%m-%d %H:%M')}"])
    s.append([])
    for label, key in (("Numbers issued", "issued"), ("Active documents", "active"),
                       ("Deleted (number kept, e.g. duplicate ticket)", "deleted"),
                       ("Missing (issued, no record)", "missing"),
                       ("Collected (signed copy accepted)", "collected")):
        s.append([label, summary[key]])
    s.append([])
    s.append(["Numbers are sequential per year and are never reused. A deleted document keeps its number."])
    s.column_dimensions["A"].width = 52
    s.column_dimensions["B"].width = 12
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
