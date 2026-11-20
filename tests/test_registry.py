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
