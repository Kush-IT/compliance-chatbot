import json

from app.web import crawl, daily
from app.web.updates import register_links, review_item

ROWS = [{"id": 5, "form": "GSTR-3B", "compliance": "Monthly return"},
        {"id": 20, "form": "Form 24Q", "compliance": "TDS return on salary"}]


def test_save_reports_new_changed_and_same(tmp_path, monkeypatch):
    monkeypatch.setattr(crawl, "STORE", tmp_path)
    page = {"url": "https://cbic-gst.gov.in/a.html", "title": "A", "text": "line one\nline two"}
    assert crawl.save(page, "cbic")["status"] == "new"
    assert crawl.save(page, "cbic") == {"status": "same", "added": []}
    page["text"] = "line one\nline two\nDue date for GSTR-3B extended to 25 Jan 2027"
    assert crawl.save(page, "cbic") == {"status": "changed", "added": ["Due date for GSTR-3B extended to 25 Jan 2027"]}


def test_due_date_change_is_flagged_and_linked_to_register():
    change = {"url": "https://cbic-gst.gov.in/pdf/notfctn-01-2027-central-tax.pdf", "title": "Notification 01/2027",
              "site": "cbic", "status": "new", "text": "Notification No. 01/2027\nThe due date for furnishing FORM GSTR-3B "
              "for December 2026 is extended till 25th January 2027.",
              "added": ["Notification No. 01/2027",
                        "The due date for furnishing FORM GSTR-3B for December 2026 is extended till 25th January 2027."]}
    item = review_item(change, ROWS)
    assert item["kind"] == "notification" and item["due_date"] == "yes"
    assert item["register_rows"] == "#5 GSTR-3B"
    assert item["excerpt"].startswith("The due date for furnishing FORM GSTR-3B")


def test_noise_is_ignored():
    ticker = {"url": "https://cbic-gst.gov.in/index.html", "title": "Home", "site": "cbic", "status": "changed",
              "text": "x", "added": ["Visitors today: 18234", "Photo gallery updated"]}
    assert review_item(ticker, ROWS) is None
    old = {"url": "https://cbic-gst.gov.in/pdf/circular-1-2017.pdf", "title": "Circular 1", "site": "cbic", "status": "new",
           "text": "Circular No. 1/2017 dated 26 June 2017\nThe due date is extended.", "added": ["The due date is extended."]}
    assert review_item(old, ROWS) is None  # pre-2020 document


def test_register_links_match_form_codes_loosely():
    assert register_links(["Form 24Q due on 31 Jan"], ROWS) == ["#20 Form 24Q"]
    assert register_links(["GSTR 3B"], ROWS) == ["#5 GSTR-3B"]


def test_daily_runs_once_a_day(tmp_path, monkeypatch, engine):
    from datetime import date
    from dataclasses import replace
    from sqlalchemy import select
    from app.facts.db import site_updates
    monkeypatch.setattr(daily, "STAMP", tmp_path / "stamp.txt")
    assert not daily.already_ran_today()
    (tmp_path / "stamp.txt").write_text(date.today().isoformat())
    assert daily.already_ran_today()

    change = {"url": "https://cbic-gst.gov.in/pdf/advisory-2026.pdf", "title": "Advisory 2026", "site": "cbic",
              "status": "new", "text": "Advisory dated 1 Dec 2026", "added": ["Late fee for GSTR-3B waived for Nov 2026"]}
    monkeypatch.setattr(daily, "prune", lambda: 0)
    monkeypatch.setattr(daily, "crawl_site", lambda name, cfg, log: {"site": name, "pages": 1, "changed": 1, "changes": [change]})
    monkeypatch.setattr(daily, "settings", replace(daily.settings, database_url=str(engine.url)))
    monkeypatch.setattr(daily, "REPORTS", tmp_path)
    monkeypatch.setattr(daily.httpx, "post", lambda *a, **k: (_ for _ in ()).throw(daily.httpx.ConnectError("off")))
    out = daily.run(["cbic"], log=lambda m: None)
    assert len(out["items"]) == 1 and "DUE DATE" in out["report"].read_text(encoding="utf-8")
    with engine.connect() as conn:
        saved = conn.execute(select(site_updates)).fetchall()
    assert len(saved) == 1 and saved[0].due_date == "yes" and saved[0].status == "new"


def test_offline_day_is_retried():
    assert not daily.reached_internet([{"site": "cbic", "pages": 0, "skipped": "blocked"}, {"site": "epfo", "pages": 0}])
    assert daily.reached_internet([{"site": "cbic", "pages": 0}, {"site": "epfo", "pages": 12}])
