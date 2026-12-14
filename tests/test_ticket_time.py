import os
import time

from app.ticket_to_form import local_iso


def test_zammad_utc_time_becomes_local_time():
    old = os.environ.get("TZ")
    os.environ["TZ"] = "EAT-3"  # UTC+3, as in production
    time.tzset()
    try:
        assert local_iso("2026-11-30T21:30:00.000Z") == "2026-12-01T00:30:00"  # next day locally
        assert local_iso("") == "" and local_iso(None) == "" and local_iso("garbage") == ""
    finally:
        if old is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = old
        time.tzset()
