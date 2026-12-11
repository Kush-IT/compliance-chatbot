"""Import the compliance register (Excel) into the facts store.

Usage: python -m app.facts.importer [path\\to\\register.xlsx]
The import replaces all rows, so it is safe to re-run after the register changes.
"""
import re
import sys
from datetime import date, datetime
from pathlib import Path

import openpyxl
from sqlalchemy import delete, insert
from sqlalchemy.engine import Engine

from app.config import settings
from app.facts.db import get_engine, obligations

HEADERS = {
    "#": "id",
    "Area": "area",
    "Compliance": "compliance",
    "Form": "form",
    "Act / regime": "act",
    "Applicability conditions": "applicability",
    "Jurisdiction": "jurisdiction",
    "Frequency": "frequency",
    "Statutory due date (permanent rule)": "due_rule",
    "Relief / extension (year-specific)": "relief",
    "Circular / notification": "circular",
    "Effective from": "effective_from",
    "Valid until": "valid_until",
    "Late fee / penalty": "penalty",
    "Law / section": "law_section",
    "Status": "status",
    "Official link": "official_link",
    "Source": "source",
}
EMPTY = {"", "—", "–", "-", "n/a"}
MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}
DATE_RE = re.compile(r"\b(\d{1,2})\s+([A-Za-z]{3})[a-z]*\.?\s+(\d{4})\b")


def parse_date(text: str | None) -> date | None:
    """First 'D Mon YYYY' date in the text, or None."""
    if not text:
        return None
    for d, mon, y in DATE_RE.findall(text):
        month = MONTHS.get(mon.lower())
        if month:
            try:
                return date(int(y), month, int(d))
            except ValueError:
                continue
    return None


def clean(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return f"{value.day} {value:%b %Y}"
    text = str(value).strip()
    return None if text.lower() in EMPTY else text


def read_register(path: Path) -> list[dict]:
    ws = openpyxl.load_workbook(path, read_only=True, data_only=True)["Register"]
    rows = ws.iter_rows(values_only=True)
    header = [str(h).strip() if h is not None else "" for h in next(rows)]
    missing = set(HEADERS) - set(header)
    if missing:
        raise ValueError(f"Register is missing columns: {sorted(missing)}")
    index = {HEADERS[h]: i for i, h in enumerate(header) if h in HEADERS}

    records = []
    for raw in rows:
        if raw[index["id"]] is None:
            continue
        rec = {key: clean(raw[i]) for key, i in index.items()}
        rec["id"] = int(raw[index["id"]])
        until = rec["valid_until"] or ""
        if until.lower().startswith("relief ends"):
            rec["relief_ends_on"], rec["valid_until_date"] = parse_date(until), None
        elif until.lower().startswith(("current", "until changed")):
            rec["relief_ends_on"], rec["valid_until_date"] = None, None
        else:
            rec["relief_ends_on"], rec["valid_until_date"] = None, parse_date(until)
        records.append(rec)
    return records


def import_register(path: Path, engine: Engine) -> int:
    records = read_register(path)
    with engine.begin() as conn:
        conn.execute(delete(obligations))
        conn.execute(insert(obligations), records)
    return len(records)


def main() -> None:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else settings.register_path
    count = import_register(path, get_engine(settings.database_url))
    print(f"Imported {count} register rows from {path}")


if __name__ == "__main__":
    main()
