"""S6: new official pages are held, approved or rejected by the expert, then answered from (with a reviewed label)."""
import json
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Column, Integer, MetaData, Table, Text, create_engine, inspect, insert, select

from app import api, pipeline
from app.facts.db import get_engine, site_updates
from app.web import crawl, manual, review
from app.web.answer import passages
from app.web.site_index import SiteIndex
from app.web.updates import queue_items

NOTICE = {"url": "https://cbic-gst.gov.in/pdf/notfctn-01-2027-central-tax.pdf", "title": "Notification 01/2027",
          "text": "Notification No. 01/2027 dated 2 Dec 2026\nThe due date for furnishing FORM GSTR-3B for "
                  "November 2026 is extended till 25th December 2026."}
ROWS = [{"id": 5, "form": "GSTR-3B", "compliance": "Monthly return"}]


@pytest.fixture
def store(tmp_path, monkeypatch):
    live, held = tmp_path / "pages", tmp_path / "quarantine"
    monkeypatch.setattr(crawl, "STORE", live)
    monkeypatch.setattr(review, "STORE", live)
    for mod in (crawl, review):
        monkeypatch.setattr(mod, "QUARANTINE", held)
        monkeypatch.setattr(mod, "REJECTED", held / "rejected.json")
    live.mkdir()
    return live, held


def _queue(engine, changes):
    items = queue_items(changes, ROWS)
    with engine.begin() as conn:
        conn.execute(insert(site_updates), [{**i, "found_on": date.today()} for i in items])
    with engine.connect() as conn:
        return [dict(r._mapping) for r in conn.execute(select(site_updates).order_by(site_updates.c.id))]


def test_daily_job_holds_new_pages_until_approved(store, engine):
    live, held = store
    r = crawl.save(dict(NOTICE), "cbic", hold=True)
    assert r["status"] == "new" and r["held"] and (held / r["page_file"]).exists()
    assert not list(live.glob("*.json")) and SiteIndex(live).pages == 0     # the bot cannot see it yet
    assert crawl.save(dict(NOTICE), "cbic", hold=True)["status"] == "same"  # not queued twice

    [row] = _queue(engine, [{**NOTICE, "site": "cbic", **r}])
    assert row["due_date"] == "yes" and row["importance"] > 0 and "#5" in row["register_rows"]

    out = review.approve(engine, [row["id"]], "register #5 updated")
    assert out == {"decided": 1, "pages_released": 1}
    page = json.loads((live / r["page_file"]).read_text(encoding="utf-8"))
    assert page["approved"] == date.today().isoformat() and not (held / r["page_file"]).exists()
    assert SiteIndex(live).pages == 1
    assert passages(page)[0].meta["reviewed"] == date.today().isoformat()
    with engine.connect() as conn:
        assert conn.execute(select(site_updates.c.status, site_updates.c.note)).one() == ("approved", "register #5 updated")


def test_rejected_text_is_not_queued_again(store, engine):
    live, held = store
    r = crawl.save(dict(NOTICE), "cbic", hold=True)
    [row] = _queue(engine, [{**NOTICE, "site": "cbic", **r}])
    review.reject(engine, [row["id"]])
    assert not (held / r["page_file"]).exists() and not list(live.glob("*.json"))
    assert crawl.save(dict(NOTICE), "cbic", hold=True)["status"] == "same"
    changed = {**NOTICE, "text": NOTICE["text"] + "\nCorrigendum: read 26th December 2026."}
    assert crawl.save(changed, "cbic", hold=True)["status"] == "new"  # new text is queued again


def test_routine_change_is_held_but_low_priority(store, engine):
    page = {"url": "https://cbic-gst.gov.in/index.html", "title": "CBIC home", "text": "Welcome\nNews ticker 2026"}
    crawl.save(dict(page), "cbic")                      # the live copy from the first crawl
    r = crawl.save({**page, "text": "Welcome\nNews ticker Dec 2026"}, "cbic", hold=True)
    [row] = _queue(engine, [{**page, "site": "cbic", **r}])
    assert row["importance"] == 0 and row["page_file"] == r["page_file"]


def test_manual_drop_is_queued_once(store, tmp_path):
    drop = tmp_path / "manual"
    (drop / "mca").mkdir(parents=True)
    doc = drop / "mca" / "General_Circular_03_2026.txt"
    doc.write_text("General Circular No. 03/2026\nThe last date for filing AOC-4 for FY 2025-26 is extended.", encoding="utf-8")
    (drop / "mca" / "General_Circular_03_2026.txt.url").write_text("https://www.mca.gov.in/circular-03-2026.pdf")
    [c] = manual.ingest(drop, log=lambda m: None)
    assert c["held"] and c["site"] == "manual-mca" and c["url"] == "https://www.mca.gov.in/circular-03-2026.pdf"
    assert c["title"] == "General Circular 03 2026"
    assert manual.ingest(drop, log=lambda m: None) == []   # same file: nothing new
    (drop / "mca" / "no_link.txt").write_text("Notification about the due date for DIR-3 KYC for this year.")
    [c2] = manual.ingest(drop, log=lambda m: None)
    assert c2["url"] == "manual://mca/no_link.txt"
    assert passages({**c2, "fetched": "2026-12-11"})[0].meta["link"] is None


def test_answer_label_says_whether_the_page_was_reviewed():
    web = {"doc": "https://cbic-gst.gov.in/a.html", "link": "https://cbic-gst.gov.in/a.html"}
    assert pipeline.web_label([web]) == pipeline.WEB_LABEL
    assert "approved on 2026-12-11" in pipeline.web_label([{**web, "reviewed": "2026-12-11"}])
    assert pipeline.web_label([{**web, "reviewed": "2026-12-11"}, web]) == pipeline.WEB_LABEL
    assert pipeline.web_label([{"doc": "gst_returns.md"}]) is None


def test_review_api(store, engine, monkeypatch):
    monkeypatch.setattr(api, "db_engine", lambda: engine)
    r = crawl.save(dict(NOTICE), "cbic", hold=True)
    [row] = _queue(engine, [{**NOTICE, "site": "cbic", **r}])
    client = TestClient(api.app)
    items = client.get("/review/items").json()
    assert [u["id"] for u in items["updates"]] == [row["id"]] and items["routine"] == []
    assert "25th December 2026" in client.get(f"/review/updates/{row['id']}/text").json()["text"]
    assert client.post("/review/updates", json={"ids": [row["id"]], "action": "approve"}).json()["pages_released"] == 1
    assert client.get("/review/items").json()["decided"][0]["status"] == "approved"
    assert "Weekly freshness report" in client.get("/review/weekly").json()["markdown"]
    assert client.post("/review/updates", json={"ids": [], "action": "approve"}).status_code == 422


def test_old_database_gets_the_new_columns(tmp_path):
    url = f"sqlite:///{tmp_path / 'old.db'}"
    old = MetaData()
    Table("site_updates", old, Column("id", Integer, primary_key=True), Column("url", Text))
    old.create_all(create_engine(url))
    cols = {c["name"] for c in inspect(get_engine(url)).get_columns("site_updates")}
    assert {"page_file", "importance", "reviewed_on", "note"} <= cols


def test_weekly_report(store, engine, tmp_path):
    from app.web.weekly import build
    live, held = store
    crawl.save(dict(NOTICE), "cbic", hold=True)
    reports = tmp_path / "reports"
    reports.mkdir()
    (reports / f"{date.today().isoformat()}.md").write_text("x")
    md = build(engine, store=live, quarantine=held, reports=reports)
    assert "Ran on 1 of 7 days" in md and "| cbic | 0 | 0 | 1 |" in md
