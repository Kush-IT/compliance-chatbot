"""Export user ratings to Excel for the expert (S3-3).

Usage: python scripts/export_feedback.py [--all]
By default only ratings the expert has not reviewed yet ("new"). Writes data/feedback/feedback-<date>.xlsx.
The expert fills the "Expert verdict" and "Correct answer" columns.
"""
import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

import openpyxl  # noqa: E402
from openpyxl.styles import Alignment, Font  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app.config import settings  # noqa: E402
from app.facts.db import feedback, get_engine  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true", help="include ratings already reviewed")
    args = ap.parse_args()

    query = select(feedback).order_by(feedback.c.rating, feedback.c.id)  # thumbs-down first
    if not args.all:
        query = query.where(feedback.c.reviewed == "new")
    with get_engine(settings.database_url).connect() as conn:
        rows = [dict(r._mapping) for r in conn.execute(query)]

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Ratings"
    headers = ["ID", "Date", "Rating", "Question", "Bot answer", "Answered from", "Sources", "User comment",
               "Expert verdict (correct / wrong)", "Correct answer and source"]
    ws.append(headers)
    for r in rows:
        sources = "; ".join(f"{s.get('title')} {s.get('link') or ''}".strip() for s in json.loads(r["sources"] or "[]"))
        ws.append([r["id"], r["created_at"], "Helpful" if r["rating"] == 1 else "Not helpful", r["question"],
                   r["answer"], r["source"], sources, r["comment"], "", ""])
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for col, width in zip("ABCDEFGHIJ", (6, 18, 12, 40, 70, 12, 50, 30, 18, 50)):
        ws.column_dimensions[col].width = width
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A2"

    out_dir = REPO / "data" / "feedback"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"feedback-{datetime.now():%Y%m%d-%H%M}.xlsx"
    wb.save(out)
    print(f"Exported {len(rows)} ratings to {out}")


if __name__ == "__main__":
    main()
