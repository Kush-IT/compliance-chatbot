"""Once-a-day update: re-crawl the official sites, find new notifications and due-date changes,
queue them for the expert, write a short report and tell the running server to reload.

  python -m app.web.daily            runs at most once per day (safe to schedule several times)
  python -m app.web.daily --force    run again today
  python -m app.web.daily --sites cbic,gst-tutorial

New and changed pages are held in quarantine (S6-1): the bot does not use them until the expert approves them
on the review page (/#review). Documents saved by hand in data/manual/<site>/ (for sites such as MCA that refuse
automated access) are queued the same way. The register is never changed automatically.
"""
import argparse
from datetime import date, datetime

from sqlalchemy import insert

from app.config import REPO_DIR, settings
from app.facts.db import get_engine, load_rows, site_updates
from app.web.crawl import SITES, STORE, crawl_site, prune
from app.web.manual import ingest
from app.web.updates import queue_items

STAMP = STORE.parent / "last_daily_run.txt"
REPORTS = REPO_DIR / "data" / "updates"
LOGS = REPO_DIR / "data" / "logs"


def already_ran_today() -> bool:
    return STAMP.exists() and STAMP.read_text(encoding="utf-8").strip() == date.today().isoformat()


def write_report(items: list[dict], stats: list[dict], path) -> None:
    lines = [f"# Official website updates, {date.today():%d %b %Y}", ""]
    for s in stats:
        note = " (site refused automated access)" if s.get("skipped") else ""
        lines.append(f"- {s['site']}: {s['pages']} pages checked, {s['changed']} new or changed{note}")
    rules = [i for i in items if i.get("importance", 1)]
    lines += ["", f"## {len(rules)} possible rule change(s) for the expert" if rules else "## Nothing that looks like a rule change today",
              f"{len(items) - len(rules)} routine page change(s) are also waiting on the review page.", ""]
    for i in rules:
        flag = "DUE DATE / LATE FEE  " if i["due_date"] == "yes" else ""
        lines.append(f"### {flag}{i['kind']}: {i['title']}")
        lines.append(f"{i['change']} page: {i['url']}")
        if i["register_rows"]:
            lines.append(f"May affect register: {i['register_rows']}")
        lines += ["", "```", i["excerpt"], "```", ""]
    path.write_text("\n".join(lines), encoding="utf-8")


def run(sites: list[str], log) -> dict:
    log(f"Removed {prune()} saved pages that are now excluded")
    stats = [crawl_site(name, SITES[name], log=log, hold=True) for name in sites]
    manual = ingest(log=log)
    if manual:
        stats.append({"site": "manual drop", "pages": len(manual), "changed": len(manual), "changes": manual})
    engine = get_engine(settings.database_url)
    items = queue_items([c for s in stats for c in s["changes"]], load_rows(engine))
    if items:
        with engine.begin() as conn:
            conn.execute(insert(site_updates), [{**i, "found_on": date.today()} for i in items])
    REPORTS.mkdir(parents=True, exist_ok=True)
    report = REPORTS / f"{date.today().isoformat()}.md"
    write_report(items, stats, report)
    log(f"{len(items)} page(s) held for review ({sum(i['due_date'] == 'yes' for i in items)} about due dates). Report: {report}")
    return {"items": items, "stats": stats, "report": report}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--no-backup", action="store_true", help="skip the backup made at the end of each run")
    ap.add_argument("--sites", help="comma-separated, default all: " + ",".join(SITES))
    args = ap.parse_args()
    if already_ran_today() and not args.force:
        print("Already ran today; use --force to run again")
        return
    LOGS.mkdir(parents=True, exist_ok=True)
    logfile = (LOGS / f"daily-{date.today().isoformat()}.log").open("a", encoding="utf-8")

    def log(msg: str) -> None:
        line = f"{datetime.now():%H:%M:%S} {msg}"
        print(line, flush=True)
        logfile.write(line + "\n")
        logfile.flush()

    out = run(args.sites.split(",") if args.sites else list(SITES), log)
    if not args.no_backup:
        from app.backup import make_backup

        try:
            make_backup(log=log)
        except Exception as exc:  # a failed backup must not hide the update results
            log(f"Backup failed: {type(exc).__name__}: {exc}")
    if reached_internet(out["stats"]):
        STAMP.write_text(date.today().isoformat(), encoding="utf-8")
    else:  # laptop offline (e.g. Wi-Fi not up yet): try again at the next trigger today
        log("No site could be reached; today's update will be retried")


def reached_internet(stats: list[dict]) -> bool:
    return any(s.get("pages", 0) > 0 for s in stats)


if __name__ == "__main__":
    main()
