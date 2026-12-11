"""Crawl the open official sites into a local store, so the bot can search them without any API key.

Usage:
  python -m app.web.crawl                 crawl every site in SITES
  python -m app.web.crawl gst-tutorial    crawl one site
Pages are saved as JSON in data/site_index/pages/. Unchanged pages are only touched, not re-saved.
Polite: obeys robots.txt, waits DELAY seconds between requests, stays inside each site's scope.
"""
import hashlib
import json
import re
import sys
import time
import urllib.robotparser
from collections import deque
from datetime import date
from pathlib import Path
from urllib.parse import urldefrag, urljoin, urlparse

import httpx

from app.config import REPO_DIR
from app.web.official import HEADERS, fetch, is_official

STORE = REPO_DIR / "data" / "site_index" / "pages"
QUARANTINE = STORE.parent / "quarantine"   # new or changed pages from the daily job, waiting for the expert (S6-1)
REJECTED = QUARANTINE / "rejected.json"    # {url: hash} the expert rejected, so the same text is not queued again
DELAY = 1.0
# Hindi copies duplicate the English text; draft Bills are not the law in force.
SKIP = re.compile(r"(hindi|[-_]bill[-_.]|/bill/|/wp-content/(plugins|themes)/|/wp-json/|/feed/|/xmlrpc|/(gu|ta|ml|or|hi|bn|te|kn|mr|pa|as)/help|gallery|contactus|feedback|privacy|disclaimer"
                  r"|sitemap|login|\.(jpg|jpeg|png|gif|svg|zip|xls|xlsx|doc|docx|mp4)$)", re.I)

SITES = {
    "gst-tutorial": {
        "seeds": ["https://tutorial.gst.gov.in/sitemap.xml", "https://tutorial.gst.gov.in/userguide/returns/index.htm"],
        "scope": ["https://tutorial.gst.gov.in/userguide/"], "max_pages": 400, "depth": 2,
    },
    "cbic": {
        "seeds": ["https://cbic-gst.gov.in/faq.html", "https://cbic-gst.gov.in/gst-acts.html",
                  "https://cbic-gst.gov.in/legalprovisions.html", "https://cbic-gst.gov.in/index.html"],
        "scope": ["https://cbic-gst.gov.in/"], "max_pages": 250, "depth": 2,
    },
    "incometax": {
        "seeds": ["https://www.incometax.gov.in/iec/foportal/help"],
        "scope": ["https://www.incometax.gov.in/iec/foportal/help"], "max_pages": 250, "depth": 3,
    },
    "epfo": {
        "seeds": ["https://www.epfo.gov.in/faq-epfo/"],
        "scope": ["https://www.epfo.gov.in/"], "max_pages": 120, "depth": 2,
    },
}


def page_path(url: str, base: Path | None = None) -> Path:
    return (base or STORE) / (hashlib.sha1(url.encode()).hexdigest()[:20] + ".json")


def rejected() -> dict:
    return json.loads(REJECTED.read_text(encoding="utf-8")) if REJECTED.exists() else {}


def links_from(html: str, base: str) -> list[str]:
    out = []
    for href in re.findall(r'href\s*=\s*["\']([^"\'#]+)', html, re.I):
        url = urldefrag(urljoin(base, href.strip()))[0]
        if url.startswith("http://"):
            url = "https://" + url[len("http://"):]
        out.append(url)
    return out


def in_scope(url: str, scope: list[str]) -> bool:
    return is_official(url) and any(url.startswith(s) for s in scope) and not SKIP.search(url)


def prune() -> int:
    """Delete saved pages that the current rules would skip."""
    removed = 0
    for path in STORE.glob("*.json"):
        if SKIP.search(json.loads(path.read_text(encoding="utf-8"))["url"]):
            path.unlink()
            removed += 1
    return removed


def robots_for(url: str) -> urllib.robotparser.RobotFileParser | None:
    parts = urlparse(url)
    rp = urllib.robotparser.RobotFileParser()
    try:
        r = httpx.get(f"{parts.scheme}://{parts.netloc}/robots.txt", headers=HEADERS, timeout=15, follow_redirects=True)
    except httpx.HTTPError:
        return None
    if r.status_code in (401, 403):
        return None  # the site refuses automated access: respect that
    rp.parse(r.text.splitlines() if r.status_code == 200 and "text/plain" in r.headers.get("content-type", "") else [])
    return rp


def save(page: dict, site: str, hold: bool = False) -> dict:
    """Write the page if new or changed. With hold=True (the daily job) a new or changed page goes to QUARANTINE
    instead of the live store: the bot does not use it until the expert approves it.
    Returns {"status": "new" | "changed" | "same", "added": lines that were not on the saved copy, "held": bool}."""
    path = page_path(page["url"])
    digest = hashlib.sha1(page["text"].encode()).hexdigest()
    today = date.today().isoformat()
    lines = [x.strip() for x in page["text"].splitlines() if x.strip()]
    if hold:
        held = page_path(page["url"], QUARANTINE)
        if held.exists() and json.loads(held.read_text(encoding="utf-8")).get("hash") == digest:
            return {"status": "same", "added": [], "held": True}  # already waiting for the expert
        if rejected().get(page["url"]) == digest:
            return {"status": "same", "added": [], "held": False}  # the expert already said no to this text
    status, added = "new", lines
    if path.exists():
        old = json.loads(path.read_text(encoding="utf-8"))
        if old.get("hash") == digest:
            old["checked"] = today
            path.write_text(json.dumps(old, ensure_ascii=False), encoding="utf-8")
            return {"status": "same", "added": []}
        before = {x.strip() for x in old.get("text", "").splitlines()}
        status, added = "changed", [x for x in lines if x not in before]
    record = {"url": page["url"], "title": page["title"], "text": page["text"], "site": site,
              "hash": digest, "fetched": today, "checked": today}
    if hold:
        QUARANTINE.mkdir(parents=True, exist_ok=True)
        path = page_path(page["url"], QUARANTINE)
    path.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    return {"status": status, "added": added, "held": hold, "page_file": path.name}


def crawl_site(name: str, cfg: dict, log=print, hold: bool = False) -> dict:
    STORE.mkdir(parents=True, exist_ok=True)
    robots = robots_for(cfg["seeds"][0])
    if robots is None:
        log(f"[{name}] robots.txt refused or unreachable: skipping site")
        return {"site": name, "pages": 0, "changed": 0, "skipped": "blocked", "changes": []}
    queue = deque((u, 0) for u in cfg["seeds"])
    seen, pages, changed, failed, changes = set(), 0, 0, 0, []
    while queue and pages < cfg["max_pages"]:
        url, depth = queue.popleft()
        if url in seen:
            continue
        seen.add(url)
        if not robots.can_fetch(HEADERS["User-Agent"], url):
            continue
        time.sleep(DELAY)
        if url.endswith(".xml"):  # sitemap: queue its pages
            try:
                xml = httpx.get(url, headers=HEADERS, timeout=20, follow_redirects=True).text
            except httpx.HTTPError:
                continue
            queue.extend((u, 1) for u in re.findall(r"<loc>\s*(.*?)\s*</loc>", xml) if in_scope(u, cfg["scope"]))
            continue
        page = fetch(url, max_pdf_pages=400, keep_html=True)
        if not page:
            failed += 1
            continue
        pages += 1
        result = save(page, name, hold)
        if result["status"] != "same":
            changed += 1
            changes.append({"url": page["url"], "title": page["title"], "site": name, "text": page["text"], **result})
        if pages % 25 == 0:
            log(f"[{name}] {pages} pages ({changed} new or changed)")
        if "html" in page and depth < cfg["depth"]:
            for link in links_from(page["html"], page["url"]):
                if link not in seen and (in_scope(link, cfg["scope"]) or (
                        link.lower().endswith(".pdf") and is_official(link) and not SKIP.search(link)
                        and urlparse(link).hostname == urlparse(url).hostname)):
                    queue.append((link, depth + 1))
    log(f"[{name}] done: {pages} pages saved or checked, {changed} new or changed, {failed} failed")
    return {"site": name, "pages": pages, "changed": changed, "failed": failed, "changes": changes}


def main() -> None:
    names = sys.argv[1:] or list(SITES)
    print(f"Removed {prune()} saved pages that are now excluded")
    for name in names:
        crawl_site(name, SITES[name])
    print(f"Store: {STORE} ({len(list(STORE.glob('*.json')))} pages)")


if __name__ == "__main__":
    main()
