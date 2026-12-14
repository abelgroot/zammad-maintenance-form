from app import doc_registry as d


def _make(ticket_id, number, date, school="School"):
    d.get_or_create_doc_number(ticket_id, number)
    c = d._connect()
    c.execute(
        "UPDATE documents SET date_of_support_completion=?, school_name=? WHERE ticket_id=?",
        (date, school, ticket_id),
    )
    c.commit()
    c.close()


def test_numbers_are_sequential_and_stable():
    a = d.get_or_create_doc_number(1, "100")
    b = d.get_or_create_doc_number(2, "101")
    assert a.endswith("00001") and b.endswith("00002")
    assert d.get_or_create_doc_number(1, "100") == a  # same ticket, same number


def test_deleted_number_is_never_reused():
    first = d.get_or_create_doc_number(1, "100")
    d.delete_document(1)
    assert d.get_or_create_doc_number(2, "101") != first
    assert d.search_documents(doc_number=first, exact=True) == []  # hidden from search


def test_date_range_uses_calendar_order_not_text_order():
    _make(1, "100", "05-12-2025")
    _make(2, "101", "20-01-2026")
    assert len(d.search_documents(date_from="01-01-2026")) == 1
    assert len(d.search_documents(date_to="31-12-2025")) == 1
    assert len(d.search_documents(date_from="2025-12-01", date_to="2026-01-31")) == 2


def test_like_wildcards_are_literal():
    _make(1, "100", "05-12-2025", school="Alpha")
    assert d.search_documents(school_name="%") == []
    assert d.search_documents(school_name="_") == []
    assert len(d.search_documents(school_name="Alp")) == 1


def test_exact_lookup():
    n = d.get_or_create_doc_number(1, "100")
    assert d.search_documents(doc_number=n, exact=True)[0]["doc_number"] == n
    assert d.search_documents(doc_number=n[:-1], exact=True) == []


def test_ministry_flag_set_filter_and_undo():
    d.get_or_create_doc_number(1, "100")
    d.get_or_create_doc_number(2, "101")
    d.set_ministry_submitted(1, True, "boss@example.org")
    row = d.search_documents(doc_number=d.get_or_create_doc_number(1, "100"), exact=True)[0]
    assert row["ministry_submitted_at"] and row["ministry_submitted_by"] == "boss@example.org"
    assert len(d.search_documents(ministry_submitted=True)) == 1
    assert len(d.search_documents(ministry_submitted=False)) == 1
    d.set_ministry_submitted(1, False, "boss@example.org")
    assert d.search_documents(ministry_submitted=True) == []


def test_ministry_flag_survives_reopen():
    d.get_or_create_doc_number(1, "100")
    d.set_signed_collected(1, True)
    d.set_ministry_submitted(1, True, "boss@example.org")
    d.reset_for_rework(1, reopened=True)
    assert len(d.search_documents(ministry_submitted=True)) == 1


def test_support_giver_filter_and_list():
    for tid, name, org in ((1, "Kaleb", 7), (2, "Meles", 8), (3, "Kaleb", 8)):
        d.get_or_create_doc_number(tid, str(100 + tid))
        c = d._connect()
        c.execute("UPDATE documents SET support_giver_name=?, organization_id=? WHERE ticket_id=?", (name, org, tid))
        c.commit(); c.close()
    assert len(d.search_documents(support_giver="Kaleb")) == 2
    assert len(d.search_documents(support_giver="Kal")) == 0  # exact match only
    assert d.list_support_givers() == ["Kaleb", "Meles"]
    assert d.list_support_givers(organization_id=7) == ["Kaleb"]


def _created(ticket_id, iso=None, request_date=None):
    d.get_or_create_doc_number(ticket_id, str(100 + ticket_id))
    c = d._connect()
    c.execute("UPDATE documents SET ticket_created_at=?, date_of_request=? WHERE ticket_id=?", (iso, request_date, ticket_id))
    c.commit(); c.close()


def test_created_range_uses_time_column_with_request_date_fallback():
    _created(1, "2026-11-30T23:45:00", "30-11-2026")
    _created(2, "2026-12-02T08:10:00", "02-12-2026")
    _created(3, None, "15-12-2026")  # not backfilled yet: falls back to the request date
    assert len(d.search_documents(created_from="2026-12-01")) == 2
    assert len(d.search_documents(created_to="30-11-2026")) == 1  # DD-MM-YYYY accepted too
    assert len(d.search_documents(created_from="2026-12-02", created_to="2026-12-02")) == 1
    assert len(d.search_documents(created_from="2026-12-10")) == 1


def test_record_document_keeps_existing_creation_time_when_none_given():
    _created(1, "2026-11-30T23:45:00", "30-11-2026")
    kw = dict(ticket_id=1, school_name="S", region="R", school_id=None, date_of_request="30-11-2026",
              date_of_support_completion="01-12-2026", pdf_path="/x.pdf", owner_login=None, support_giver_name="A",
              detail_issue="i", resolution_method="r", organization_id=None)
    d.record_document(**kw)  # no ticket_created_at: keep what we have
    row = d.search_documents(created_from="2026-11-30", created_to="2026-11-30")
    assert len(row) == 1 and row[0]["ticket_created_at"] == "2026-11-30T23:45:00"
    d.record_document(ticket_created_at="2026-11-30T23:50:00", **kw)
    assert d.search_documents(created_from="2026-11-30")[0]["ticket_created_at"] == "2026-11-30T23:50:00"
