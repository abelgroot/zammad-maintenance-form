import os
import sys

# Settings are read at import time, so set a throwaway environment first.
os.environ.setdefault("ZAMMAD_URL", "http://zammad.invalid")
os.environ.setdefault("ZAMMAD_TOKEN", "test-token")
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))


import pytest


@pytest.fixture(autouse=True)
def isolated_output(tmp_path, monkeypatch):
    """Every test gets its own SQLite files."""
    from app import access_control, doc_registry
    from app.config import settings

    monkeypatch.setattr(settings, "output_dir", str(tmp_path))
    for mod in (doc_registry, access_control):
        monkeypatch.setattr(mod, "_DB_PATH", str(tmp_path / "doc_numbers.sqlite3"))
        monkeypatch.setattr(mod, "_schema_ready", False)
    yield
