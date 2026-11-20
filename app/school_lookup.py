import os
import re
from functools import lru_cache

import openpyxl

from app.config import settings


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


_NAME_ALIASES = {"school name", "name"}
_REGION_ALIASES = {"region"}
_ID_ALIASES = {"school id", "id"}


def _find_header_row(rows_iter):
    """Scans the first few rows for one that looks like a header
    (contains a cell matching one of the name aliases), skipping any
    title row above it. Returns (header_list, remaining_rows_iterator).
    """
    buffered = []
    for row in rows_iter:
        buffered.append(row)
        lowered = {str(c).strip().lower() for c in row if c}
        if lowered & _NAME_ALIASES:
            header = [str(c).strip().lower() if c else "" for c in row]
            return header
        if len(buffered) > 5:
            break
    raise ValueError("could not find a header row with a 'School Name' column")


@lru_cache(maxsize=1)
def _load_index() -> dict[tuple[str, str], str]:
    """Maps (normalized school name, normalized region) -> School ID.

    Expects a workbook where, somewhere in the first few rows, there is a
    header row with columns for school name, region, and school id
    (accepting "ID" as well as "School ID", "Name" as well as "School Name").
    A title row above the header (e.g. "SchoolNet List") is tolerated.
    """
    path = settings.school_lookup_path
    if not os.path.exists(path):
        return {}

    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb.active

    rows = ws.iter_rows(values_only=True)
    header = _find_header_row(rows)

    def find_col(aliases):
        for alias in aliases:
            if alias in header:
                return header.index(alias)
        return None

    name_col = find_col(_NAME_ALIASES)
    region_col = find_col(_REGION_ALIASES)
    id_col = find_col(_ID_ALIASES)
    if name_col is None or id_col is None:
        raise ValueError(
            "school lookup workbook must have a school name column and an "
            "ID column"
        )

    index: dict[tuple[str, str], str] = {}
    for row in rows:
        if not row or name_col >= len(row):
            continue
        name = row[name_col]
        region = row[region_col] if region_col is not None and region_col < len(row) else None
        school_id = row[id_col] if id_col < len(row) else None
        if name and school_id is not None:
            index[(_normalize(str(name)), _normalize(str(region or "")))] = str(
                school_id
            ).strip()
    return index


def lookup_school_id(school_name: str, region: str) -> str | None:
    index = _load_index()
    key = (_normalize(school_name), _normalize(region))
    if key in index:
        return index[key]
    # fall back to matching on name alone if region didn't match
    for (name, _region), school_id in index.items():
        if name == _normalize(school_name):
            return school_id
    return None


def reload_lookup() -> None:
    _load_index.cache_clear()
