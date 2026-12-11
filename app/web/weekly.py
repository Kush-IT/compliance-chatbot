"""S6-3: weekly freshness report. How current is what the bot knows, and what is waiting for the expert?

  python -m app.web.weekly      writes data/updates/weekly-<date>.md (also shown on the review page)
"""
import json
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.engine import Engine

from app.config import settings
from app.facts.db import feedback, get_engine, site_updates, web_review
from app.web.answer import is_stale
from app.web.crawl import QUARANTINE, SITES, STORE
from app.web.daily import REPORTS

REFUSING = "mca.gov.in, incometaxindia.gov.in, gst.gov.in, labour.gov.in, pib.gov.in, indiacode.nic.in"
DROP_HINT = "save documents from these sites by hand in data/manual/<site>/"


def _pages(folder: Path) -> list[dict]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in folder.glob("*.json")
            if p.name != "rejected.json"] if folder.is_dir() else []


def _all(engine: Engine, table) -> list[dict]:
    with engine.connect() as conn:
        return [dict(r._mapping) for r in conn.execute(select(table))]


def _day(value) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    return value if isinstance(value, date) else None


def build(engine: Engine, today: date | None = None, store: Path = STORE, quarantine: Path = QUARANTINE,
          reports: Path = REPORTS) -> str:
    today = today or date.today()
    start = today - timedelta(days=6)
    week = [start + timedelta(days=i) for i in range(7)]
    this_week = lambda d: d is not None and start <= d <= today

    ran = [d for d in week if (reports / f"{d.isoformat()}.md").exists()]
    missed = [d for d in week if d not in ran]
    out = [f"# Weekly freshness report, {start:%d %b} to {today:%d %b %Y}", "",
           "## Daily update", f"Ran on {len(ran)} of 7 days."
           + (f" Not run: {', '.join(f'{d:%a %d %b}' for d in missed)}." if missed else ""),
           "(The daily job is not scheduled automatically; run `python -m app.web.daily` or register the task.)"
           if len(ran) < 7 else "", ""]

    live, held = _pages(store), _pages(quarantine)
    out += ["## Official pages", "| Site | Live pages | Out of date (not used) | Waiting for review | Last checked |",
            "|---|---|---|---|---|"]
    sites = sorted({p.get("site", "?") for p in live + held} | set(SITES))
    for site in sites:
        mine = [p for p in live if p.get("site") == site]
        checked = max((p.get("checked") or p.get("fetched") or "" for p in mine), default="")
        old = checked and date.fromisoformat(checked) < start
        out.append(f"| {site} | {len(mine)} | {sum(is_stale(p) for p in mine)} | "
                   f"{sum(p.get('site') == site for p in held)} | {checked or 'never'}{' (over a week ago)' if old else ''} |")
    out += ["", f"Sites that refuse automated access (never worked around): {REFUSING}; {DROP_HINT}.", ""]

    ups = _all(engine, site_updates)
    found = [u for u in ups if this_week(_day(u["found_on"]))]
    decided = [u for u in ups if this_week(_day(u.get("reviewed_on")))]
    waiting = [u for u in ups if u["status"] == "new"]
    rules = [u for u in waiting if u.get("importance") != 0]
    oldest = min((_day(u["found_on"]) for u in waiting), default=None)
    status = Counter(u["status"] for u in decided)
    out += ["## Website updates for the expert",
            f"- Found this week: {len(found)} ({sum(u.get('importance') != 0 for u in found)} possible rule changes, "
            f"{sum(u['due_date'] == 'yes' for u in found)} about due dates or late fees)",
            f"- Decided this week: {status.get('approved', 0)} approved, {status.get('rejected', 0)} rejected",
            f"- Waiting: {len(waiting)} ({len(rules)} possible rule changes, {len(waiting) - len(rules)} routine)"
            + (f"; oldest found {oldest:%d %b} ({(today - oldest).days} days ago)" if oldest else "")]
    for u in sorted(rules, key=lambda u: -(u.get("importance") or 0))[:10]:
        flag = "DUE DATE: " if u["due_date"] == "yes" else ""
        out.append(f"  - {flag}{u['kind']}: {u['title']} ({u['url']})"
                   + (f"; may affect register {u['register_rows']}" if u["register_rows"] else ""))
    out.append("")

    from app.speed import speed_summary

    sp = speed_summary(reports.parent / "logs", week)
    out += ["## Answer speed (target: within 30 s)",
            f"- {sp['count']} answers; median {sp['median']} s, 90% within {sp['p90']} s; {sp['within_30s']}% within 30 s"
            if sp else "- No questions logged this week", ""]

    web = _all(engine, web_review)
    rated = [f for f in _all(engine, feedback) if this_week(_day(f["created_at"]))]
    out += ["## Answers and ratings",
            f"- Answers from live websites waiting for review: {sum(w['status'] == 'new' for w in web)}",
            f"- Ratings this week: {sum(f['rating'] > 0 for f in rated)} helpful, {sum(f['rating'] < 0 for f in rated)} not helpful",
            f"- Not-helpful ratings not yet checked (all time): "
            f"{sum(f['rating'] < 0 and f['reviewed'] == 'new' for f in _all(engine, feedback))}", ""]
    return "\n".join(line for line in out if line is not None)


def main() -> None:
    REPORTS.mkdir(parents=True, exist_ok=True)
    path = REPORTS / f"weekly-{date.today().isoformat()}.md"
    path.write_text(build(get_engine(settings.database_url)), encoding="utf-8")
    print(f"Weekly report: {path}")


if __name__ == "__main__":
    main()
