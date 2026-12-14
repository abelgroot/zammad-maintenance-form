import io

from openpyxl import load_workbook

from app.excel_export import build_xlsx, safe_cell


def test_formula_injection_is_neutralised():
    assert safe_cell("=HYPERLINK(\"http://x\")").startswith("'")
    assert safe_cell("+1") == "'+1"
    assert safe_cell("normal text") == "normal text"
    assert safe_cell(5) == 5


def _book(rows, ministry):
    return load_workbook(io.BytesIO(build_xlsx(rows, ministry, {"School name": "Alpha"})))


def test_export_columns_and_rows():
    rows = [{"doc_number": "MSF-2026-00001", "school_name": "=cmd", "signed_collected": 1,
             "ministry_submitted_at": "2026-12-04T10:00:00", "ministry_submitted_by": "boss@example.org",
             "detail_issue": "Router down", "resolution_method": "Replaced"}]
    wb = _book(rows, True)
    ws = wb["Documents"]
    header = [c.value for c in ws[1]]
    assert "Submitted to Ministry" in header
    data = dict(zip(header, [c.value for c in ws[2]]))
    assert data["Status"] == "Collected"
    assert data["School"] == "'=cmd"  # stored as text, not a formula
    assert data["Submitted to Ministry"] == "04-12-2026 10:00"
    assert wb["Filters"]["A2"].value == "Documents"


def test_school_export_has_no_ministry_columns():
    ws = _book([{"doc_number": "MSF-2026-00002"}], False)["Documents"]
    assert "Submitted to Ministry" not in [c.value for c in ws[1]]


def test_export_shows_ticket_created_time_or_falls_back_to_date():
    rows = [{"doc_number": "A", "ticket_created_at": "2026-12-04T09:30:00", "date_of_request": "04-12-2026"},
            {"doc_number": "B", "date_of_request": "05-12-2026"}]
    ws = _book(rows, False)["Documents"]
    col = [c.value for c in ws[1]].index("Ticket created") + 1
    assert ws.cell(2, col).value == "04-12-2026 09:30"
    assert ws.cell(3, col).value == "05-12-2026"
