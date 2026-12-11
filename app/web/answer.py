"""Answer from live official pages, with the same prompt, citation and number checks as the knowledge files."""
import re
from datetime import date

from rank_bm25 import BM25Plus  # stays positive on the few passages one page gives

from app.rag.chunker import MAX_CHARS, Chunk
from app.rag.index import tokens
from app.rag.ollama import embed
from app.rag.retrieve import Hit, rrf
from app.web import official

MAX_PAGES = 3
KEYWORD_CANDIDATES = 12


YEAR_RE = re.compile(r"(?<!\d)(20[0-3]\d)(?!\d)")
STALE_BEFORE = 2020  # e.g. CBIC's 2017 FAQ on the Model GST Law: fetched today, but out of date


def doc_year(page: dict) -> int | None:
    """Newest year named in the title, address or opening text: a rough guide to how current a document is."""
    head = f"{page.get('title', '')} {page.get('url', '')} {page.get('text', '')[:3000]}"
    this_year = date.today().year
    years = [int(y) for y in YEAR_RE.findall(head) if int(y) <= this_year]
    return max(years) if years else None


def is_stale(page: dict) -> bool:
    year = doc_year(page)
    return year is not None and year < STALE_BEFORE


def passages(page: dict) -> list[Chunk]:
    """Split a page into passages of about MAX_CHARS, keeping whole lines."""
    out, cur = [], ""
    for line in page["text"].splitlines():
        if cur and len(cur) + len(line) + 1 > MAX_CHARS:
            out.append(cur)
            cur = ""
        cur = f"{cur}\n{line}" if cur else line[:MAX_CHARS]
    if cur:
        out.append(cur)
    fetched = page.get("fetched") or date.today().isoformat()
    year = doc_year(page)
    when = f"document year {year}; fetched {fetched}" if year else f"document date unknown; fetched {fetched}"
    meta = {"doc": page["url"], "source": page["title"], "link": page["url"], "date": when,
            "area": "web", "title": page["title"]}
    return [Chunk(f"{page['url']}#{i}", f"{page['title']}\n{text}", dict(meta)) for i, text in enumerate(out)]


def gather(question: str, search=official.search, fetch=official.fetch) -> list[Chunk]:
    chunks: list[Chunk] = []
    pages = 0
    for result in search(question):
        if pages >= MAX_PAGES:
            break
        page = fetch(result["url"])
        if page and not is_stale(page):
            chunks.extend(passages(page))
            pages += 1
    return chunks


def rerank(question: str, shortlist: list[tuple[Chunk, float]], k: int = 3, embed_fn=embed) -> list[Hit]:
    """bge-m3 similarity on a keyword shortlist, merged with the keyword order by RRF."""
    if not shortlist:
        return []
    vectors = embed_fn([question] + [c.text for c, _ in shortlist])
    q = vectors[0]
    sims = {c.id: sum(a * b for a, b in zip(q, v)) for (c, _), v in zip(shortlist, vectors[1:])}
    kw = [(c.id, score) for c, score in shortlist]
    fused = rrf(sorted(sims.items(), key=lambda x: -x[1]), kw)
    by_id = {c.id: c for c, _ in shortlist}
    top = sorted(fused, key=lambda cid: -fused[cid])[:k]
    return [Hit(by_id[c], fused[c], sims.get(c, 0.0), dict(kw).get(c, 0.0)) for c in top]


def keyword_shortlist(question: str, chunks: list[Chunk], bm25=None, n: int = KEYWORD_CANDIDATES):
    bm25 = bm25 or BM25Plus([tokens(c.text) for c in chunks])
    scores = bm25.get_scores(tokens(question))
    best = sorted(range(len(chunks)), key=lambda i: -scores[i])[:n]
    return [(chunks[i], float(scores[i])) for i in best]


def rank(question: str, chunks: list[Chunk], k: int = 3, embed_fn=embed) -> list[Hit]:
    if not chunks:
        return []
    return rerank(question, keyword_shortlist(question, chunks), k, embed_fn)


def web_hits(question: str) -> list[Hit]:
    return rank(question, gather(question))
