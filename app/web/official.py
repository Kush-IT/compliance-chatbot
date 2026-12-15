"""Search and read official Indian government websites only.

Every URL is checked against ALLOWED_DOMAINS before it is fetched, after redirects, and before it is cited.
"""
import io
import re
import time
from html.parser import HTMLParser
from urllib.parse import urlparse

import httpx

from app.config import settings

ALLOWED_DOMAINS = (
    "cbic-gst.gov.in", "cbic.gov.in", "gst.gov.in", "gstcouncil.gov.in",
    "incometax.gov.in", "incometaxindia.gov.in",
    "mca.gov.in",
    "epfindia.gov.in", "epfo.gov.in", "esic.gov.in", "labour.gov.in", "shramsuvidha.gov.in",
    "egazette.gov.in", "indiacode.nic.in", "pib.gov.in", "finmin.gov.in",
)
SEARCH_URL = "https://api.search.brave.com/res/v1/web/search"
HEADERS = {"User-Agent": "compliance-bot/0.1 (official-source lookup)"}
MAX_BYTES = 8_000_000
MAX_PDF_PAGES = 60
CACHE_SECONDS = 24 * 3600
CACHE_PAGES = 300
_cache: dict[str, tuple[float, dict | None]] = {}


def is_official(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and any(host == d or host.endswith("." + d) for d in ALLOWED_DOMAINS)


def search(question: str, key: str | None = None, count: int = 10) -> list[dict]:
    """Brave web search limited to official sites. Returns [{title, url, snippet}] on allowed domains only."""
    key = key or settings.brave_api_key
    if not key:
        return []
    sites = " OR ".join(f"site:{d}" for d in ALLOWED_DOMAINS)
    r = httpx.get(SEARCH_URL, params={"q": f"{question} ({sites})", "count": count, "country": "IN"},
                  headers={"X-Subscription-Token": key, "Accept": "application/json"}, timeout=15)
    r.raise_for_status()
    results = r.json().get("web", {}).get("results", [])
    return [{"title": x.get("title", ""), "url": x["url"], "snippet": x.get("description", "")}
            for x in results if x.get("url") and is_official(x["url"])]


class _TextParser(HTMLParser):
    SKIP = {"script", "style", "noscript", "nav", "header", "footer", "svg"}
    BLOCK = {"p", "div", "li", "tr", "br", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "td"}

    def __init__(self):
        super().__init__()
        self.parts, self.skip, self.title, self._in_title = [], 0, "", False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        if tag == "title":
            self._in_title = True
        if tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self.skip:
            self.parts.append(data)


def html_to_text(html: str) -> tuple[str, str]:
    parser = _TextParser()
    parser.feed(html)
    text = re.sub(r"[ \t\r\f\v]+", " ", "".join(parser.parts))
    text = "\n".join(line.strip() for line in text.splitlines() if line.strip())
    return parser.title.strip(), text


def pdf_to_text(data: bytes, max_pages: int = MAX_PDF_PAGES) -> str:
    import pymupdf

    with pymupdf.open(stream=io.BytesIO(data), filetype="pdf") as doc:
        return "\n".join(doc[i].get_text() for i in range(min(len(doc), max_pages)))


def fetch(url: str, max_pdf_pages: int = MAX_PDF_PAGES, keep_html: bool = False) -> dict | None:
    """Fetch an official page and return {url, title, text}, or None if it is blocked, too big or not official."""
    if not is_official(url):
        return None
    hit = None if keep_html else _cache.get(url)  # crawls skip the in-memory cache
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]
    page = None
    try:
        with httpx.Client(follow_redirects=True, timeout=20, headers=HEADERS) as client:
            r = client.get(url)
        final = str(r.url)
        if r.status_code == 200 and is_official(final) and len(r.content) <= MAX_BYTES:
            kind = r.headers.get("content-type", "").lower()
            if "pdf" in kind or final.lower().endswith(".pdf"):
                title, text = final.rsplit("/", 1)[-1], pdf_to_text(r.content, max_pdf_pages)
            elif "html" in kind or "text" in kind:
                title, text = html_to_text(r.text)
            else:
                title, text = "", ""
            if len(text) > 200:
                page = {"url": final, "title": title or final, "text": text}
                if keep_html and "html" in kind:
                    page["html"] = r.text
    except (httpx.HTTPError, ValueError, RuntimeError):
        page = None
    if not keep_html:
        _cache[url] = (time.time(), page)
        while len(_cache) > CACHE_PAGES:  # a long-running server must not keep every page it ever fetched
            _cache.pop(next(iter(_cache)))
    return page
