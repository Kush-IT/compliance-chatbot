"""Spot what matters in the pages the daily crawl found new or changed."""
import re

from app.facts.matcher import FORM_CODE
from app.web.answer import is_stale

KIND = [  # first match wins, checked against the address and title
    ("notification", re.compile(r"notif|\bnn[-_]|\bnotfctn", re.I)),
    ("circular", re.compile(r"circular", re.I)),
    ("advisory", re.compile(r"advisor", re.I)),
    ("order", re.compile(r"\border\b|removal.of.difficult", re.I)),
    ("press release", re.compile(r"press|pib", re.I)),
    ("FAQ", re.compile(r"faq", re.I)),
]
DUE = re.compile(r"\b(due date|last date|extend(ed|s|ing)?|extension|late fee|waive[rd]?|amnesty|time limit"
                 r"|on or before)\b", re.I)
TOPIC = re.compile(r"\b(notification|circular|advisory|order|amend(ed|ment)|rate|rescind|insert(ed)?|omit(ted)?"
                   r"|substitut(ed|ion)|with effect from|w\.e\.f\.?)\b", re.I)
MAX_LINES = 6


def _code(text: str) -> str:
    return re.sub(r"[-\s]", "", text).upper()


def kind_of(change: dict) -> str:
    where = f"{change['url']} {change.get('title', '')}"
    return next((k for k, rx in KIND if rx.search(where)), "page")


def register_links(lines: list[str], rows: list[dict]) -> list[str]:
    """Register rows whose form code appears in the lines, e.g. '#5 GSTR-3B'."""
    codes = {_code(m) for line in lines for m in FORM_CODE.findall(line)}
    out = []
    for r in rows:
        forms = {_code(m) for m in FORM_CODE.findall(r.get("form") or "")}
        if codes & forms:
            out.append(f"#{r['id']} {r.get('form') or r.get('compliance')}")
    return out


def review_item(change: dict, rows: list[dict]) -> dict | None:
    """One review entry for a new or changed page, or None when nothing in it looks like a rule change."""
    if is_stale({"url": change["url"], "title": change.get("title", ""), "text": change.get("text", "")}):
        return None
    kind = kind_of(change)
    candidates = change["added"] if change["status"] == "changed" else change["added"][:80]
    hits = list(dict.fromkeys(x for x in candidates if DUE.search(x) or TOPIC.search(x)))  # pages repeat lines
    if change["status"] == "changed" and not hits:
        return None  # layout or news-ticker change
    if change["status"] == "new" and kind == "page" and not any(DUE.search(x) for x in hits):
        return None  # an ordinary new web page, not a rule
    due = [x for x in hits if DUE.search(x)]
    shown = (due + [x for x in hits if x not in due])[:MAX_LINES] or change["added"][:2]
    return {
        "url": change["url"], "title": change.get("title"), "site": change.get("site"), "change": change["status"],
        "kind": kind, "due_date": "yes" if due else "no",
        "register_rows": "; ".join(register_links(hits or shown, rows)),
        "excerpt": "\n".join(x[:300] for x in shown),
    }


def importance(item: dict) -> int:
    return (2 if item["due_date"] == "yes" else 0) + (2 if item["register_rows"] else 0) + (item["kind"] != "page")


def routine_item(change: dict) -> dict:
    """A held page with nothing that looks like a rule change (layout, news ticker, ordinary new page).
    It still waits for the expert, but in the "routine" list that can be approved in one click."""
    return {"url": change["url"], "title": change.get("title"), "site": change.get("site"), "change": change["status"],
            "kind": "page", "due_date": "no", "register_rows": "",
            "excerpt": "\n".join(x[:300] for x in change["added"][:3])}


def queue_items(changes: list[dict], rows: list[dict]) -> list[dict]:
    """One review row per held page, most important first. Out-of-date documents are dropped, never queued."""
    from app.web.crawl import QUARANTINE

    items = []
    for c in changes:
        if is_stale({"url": c["url"], "title": c.get("title", ""), "text": c.get("text", "")}):
            held = QUARANTINE / c.get("page_file", "")
            if c.get("held") and held.is_file():
                held.unlink()
            continue
        item = review_item(c, rows) or routine_item(c)
        item["importance"] = importance(item)
        if c.get("held"):
            item["page_file"] = c.get("page_file")
        items.append(item)
    return sorted(items, key=lambda x: -x["importance"])
