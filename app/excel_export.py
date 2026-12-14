"""Excel export of a filtered document list (what the user sees on the Forms page)."""
import io
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def safe_cell(value):
    """Ticket text is user-supplied; a string starting with '=' (etc.) would be
    stored as a live formula. Prefix it with an apostrophe-like quote so Excel
    shows it as text (formula/CSV injection guard)."""
    if isinstance(value, str) and value.startswith(_FORMULA_START):
        return "'" + value
    return value


def _created(d: dict) -> str:
    """Ticket creation as 'DD-MM-YYYY HH:MM' (date only if the time is unknown)."""
    at = d.get("ticket_created_at")
    if at:
        return datetime.fromisoformat(at).strftime("%d-%m-%Y %H:%M")
    return d.get("date_of_request") or ""


def _status(d: dict) -> str:
    if d.get("signed_collected"):
        return "Collected"
    if d.get("has_signed_file"):
        return "Pending review"
    if d.get("signed_rejected_at"):
        return "Rejected"
    return "Not collected"


def build_xlsx(rows: list[dict], include_ministry: bool, filters: dict) -> bytes:
    cols = [
        ("Document No.", 18), ("Ticket #", 10), ("School", 34), ("School ID", 11), ("Region", 16),
        ("Support giver", 20), ("Ticket created", 17), ("Completed", 12), ("Status", 15),
    ]
    if include_ministry:
        cols += [("Submitted to Ministry", 20), ("Recorded by", 26)]
    cols += [("Reopened", 10), ("Detail issue", 60), ("Method taken to resolve", 60)]

    wb = Workbook()
    ws = wb.active
    ws.title = "Documents"
    ws.append([c for c, _ in cols])
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="12305C")
        c.alignment = Alignment(vertical="center", wrap_text=True)
    for d in rows:
        line = [
            d.get("doc_number"), d.get("ticket_number"), d.get("school_name"), d.get("school_id"),
            d.get("region"), d.get("support_giver_name"), _created(d),
            d.get("date_of_support_completion"), _status(d),
        ]
        if include_ministry:
            at = d.get("ministry_submitted_at")
            line += [
                datetime.fromisoformat(at).strftime("%d-%m-%Y %H:%M") if at else "",
                d.get("ministry_submitted_by") or "",
            ]
        line += ["Yes" if d.get("ticket_open") else "", d.get("detail_issue"), d.get("resolution_method")]
        ws.append([safe_cell(v if v is not None else "") for v in line])
    for i, (_, w) in enumerate(cols, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(vertical="top", wrap_text=True)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions

    info = wb.create_sheet("Filters")
    info.append(["Exported", datetime.now().strftime("%d-%m-%Y %H:%M")])
    info.append(["Documents", len(rows)])
    for k, v in filters.items():
        if v not in (None, ""):
            info.append([k, safe_cell(str(v))])
    info.column_dimensions["A"].width = 22
    info.column_dimensions["B"].width = 40

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
