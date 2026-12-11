"""S6-2: the expert's decisions on what the daily job found. Approve = the held page goes live and the bot may
answer from it (labelled "reviewed by the expert"). Reject = the held copy is deleted and that exact text is
never queued again. The register itself is still edited only by the expert (then re-import and /reload)."""
import json
from datetime import date

from sqlalchemy import select, update
from sqlalchemy.engine import Engine

from app.facts.db import site_updates
from app.web.crawl import QUARANTINE, REJECTED, STORE, rejected


def _rows(engine: Engine, ids: list[int]) -> list[dict]:
    with engine.connect() as conn:
        return [dict(r._mapping) for r in conn.execute(select(site_updates).where(site_updates.c.id.in_(ids)))]


def _mark(engine: Engine, urls: set[str], status: str, note: str | None) -> int:
    """Every pending row for the same page gets the decision (a page can change twice before review)."""
    with engine.begin() as conn:
        return conn.execute(update(site_updates)
                            .where(site_updates.c.url.in_(urls), site_updates.c.status == "new")
                            .values(status=status, reviewed_on=date.today(), note=note or None)).rowcount


def approve(engine: Engine, ids: list[int], note: str | None = None) -> dict:
    released = 0
    rows = _rows(engine, ids)
    for r in rows:
        held = QUARANTINE / (r["page_file"] or "")
        if r["page_file"] and held.is_file():
            page = json.loads(held.read_text(encoding="utf-8"))
            page["approved"] = date.today().isoformat()
            STORE.mkdir(parents=True, exist_ok=True)
            (STORE / held.name).write_text(json.dumps(page, ensure_ascii=False), encoding="utf-8")
            held.unlink()
            released += 1
    return {"decided": _mark(engine, {r["url"] for r in rows}, "approved", note), "pages_released": released}


def reject(engine: Engine, ids: list[int], note: str | None = None) -> dict:
    rows = _rows(engine, ids)
    seen = rejected()
    for r in rows:
        held = QUARANTINE / (r["page_file"] or "")
        if r["page_file"] and held.is_file():
            seen[r["url"]] = json.loads(held.read_text(encoding="utf-8"))["hash"]
            held.unlink()
    if rows:
        QUARANTINE.mkdir(parents=True, exist_ok=True)
        REJECTED.write_text(json.dumps(seen, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"decided": _mark(engine, {r["url"] for r in rows}, "rejected", note)}


def held_text(engine: Engine, item_id: int) -> dict | None:
    rows = _rows(engine, [item_id])
    if not rows:
        return None
    r = rows[0]
    for folder in (QUARANTINE, STORE):  # after approval the page is in the live store
        f = folder / (r["page_file"] or "")
        if r["page_file"] and f.is_file():
            page = json.loads(f.read_text(encoding="utf-8"))
            return {"title": page["title"], "url": page["url"], "text": page["text"]}
    return None
