"""Export user ratings and live-website answers to Excel for the expert.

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
from app.facts.db import feedback, get_engine, site_updates, web_review  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true", help="include ratings already reviewed")
    args = ap.parse_args()

    query = select(feedback).order_by(feedback.c.rating, feedback.c.id)  # thumbs-down first
    if not args.all:
        query = query.where(feedback.c.reviewed == "new")
    web_query = select(web_review).order_by(web_review.c.id)
    if not args.all:
        web_query = web_query.where(web_review.c.status == "new")
    with get_engine(settings.database_url).connect() as conn:
        rows = [dict(r._mapping) for r in conn.execute(query)]
        web_rows = [dict(r._mapping) for r in conn.execute(web_query)]
        upd_query = select(site_updates).order_by(site_updates.c.due_date.desc(), site_updates.c.id)
        if not args.all:
            upd_query = upd_query.where(site_updates.c.status == "new")
        updates = [dict(r._mapping) for r in conn.execute(upd_query)]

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

    # Second sheet: answers taken live from official websites. Approved ones go into the knowledge files.
    ws2 = wb.create_sheet("Live website answers")
    ws2.append(["ID", "Date", "Question", "Bot answer", "Pages cited", "Text the answer was built from",
                "Expert verdict (approve / reject)", "Notes"])
    for r in web_rows:
        pages = "; ".join(f"{s.get('title')} {s.get('link')} ({s.get('date')})" for s in json.loads(r["sources"] or "[]"))
        text = "\n\n".join(f"[{x['n']}] {x['text']}" for x in json.loads(r["passages"] or "[]"))
        ws2.append([r["id"], r["created_at"], r["question"], r["answer"], pages, text[:32000], "", ""])
    for cell in ws2[1]:
        cell.font = Font(bold=True)
    for col, width in zip("ABCDEFGH", (6, 18, 40, 60, 50, 90, 20, 40)):
        ws2.column_dimensions[col].width = width
    for row in ws2.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    ws2.freeze_panes = "A2"

    # Third sheet: changes the daily update found on official sites. The expert updates the register from these.
    ws3 = wb.create_sheet("Website updates")
    ws3.append(["ID", "Found on", "Due date / late fee?", "Kind", "Title", "Link", "New or changed", "May affect register",
                "What changed", "Expert action (applied / no action)", "Notes"])
    for r in updates:
        ws3.append([r["id"], r["found_on"], r["due_date"], r["kind"], r["title"], r["url"], r["change"],
                    r["register_rows"], r["excerpt"], "", ""])
    for cell in ws3[1]:
        cell.font = Font(bold=True)
    for col, width in zip("ABCDEFGHIJK", (6, 12, 12, 14, 40, 50, 10, 25, 80, 20, 30)):
        ws3.column_dimensions[col].width = width
    for row in ws3.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    ws3.freeze_panes = "A2"

    out_dir = REPO / "data" / "feedback"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"feedback-{datetime.now():%Y%m%d-%H%M}.xlsx"
    wb.save(out)
    print(f"Exported {len(rows)} ratings, {len(web_rows)} website answers and {len(updates)} website updates to {out}")


if __name__ == "__main__":
    main()
