from datetime import date

from app.facts.db import load_rows
from app.facts.importer import import_register, parse_date


def test_parse_date():
    assert parse_date("Relief ends 31 Jan 2027") == date(2027, 1, 31)
    assert parse_date("15 Sep 2026 (expired)") == date(2026, 9, 15)
    assert parse_date("Until changed") is None
    assert parse_date(None) is None


def test_import_reads_rows_and_dates(imported):
    rows = {r["id"]: r for r in load_rows(imported)}
    assert len(rows) == 4
    assert rows[1]["form"] is None  # "—" becomes empty
    assert rows[2]["relief_ends_on"] == date(2026, 12, 31) and rows[2]["valid_until_date"] is None
    assert rows[3]["valid_until_date"] == date(2026, 3, 31)
    assert rows[4]["valid_until_date"] is None  # "Current scheme ..." is not an end date


def test_reimport_replaces_rows(imported, register_xlsx):
    import_register(register_xlsx, imported)
    assert len(load_rows(imported)) == 4
