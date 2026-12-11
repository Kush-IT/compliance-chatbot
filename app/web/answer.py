"""Answer from live official pages, with the same prompt, citation and number checks as the knowledge files."""
from datetime import date

from rank_bm25 import BM25Plus  # stays positive on the few passages one page gives

from app.rag.chunker import MAX_CHARS, Chunk
from app.rag.index import tokens
from app.rag.ollama import embed
from app.rag.retrieve import Hit, rrf
from app.web import official

MAX_PAGES = 3
KEYWORD_CANDIDATES = 12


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
    today = date.today().isoformat()
    meta = {"doc": page["url"], "source": page["title"], "link": page["url"], "date": f"fetched {today}",
            "area": "web", "title": page["title"]}
    return [Chunk(f"{page['url']}#{i}", f"{page['title']}\n{text}", dict(meta)) for i, text in enumerate(out)]


def gather(question: str, search=official.search, fetch=official.fetch) -> list[Chunk]:
    chunks: list[Chunk] = []
    pages = 0
    for result in search(question):
        if pages >= MAX_PAGES:
            break
        page = fetch(result["url"])
        if page:
            chunks.extend(passages(page))
            pages += 1
    return chunks


def rank(question: str, chunks: list[Chunk], k: int = 3, embed_fn=embed) -> list[Hit]:
    """Keyword shortlist, then bge-m3 similarity on the shortlist, merged by RRF."""
    if not chunks:
        return []
    bm25 = BM25Plus([tokens(c.text) for c in chunks])
    scores = bm25.get_scores(tokens(question))
    shortlist = sorted(range(len(chunks)), key=lambda i: -scores[i])[:KEYWORD_CANDIDATES]
    vectors = embed_fn([question] + [chunks[i].text for i in shortlist])
    q = vectors[0]
    sims = {chunks[i].id: sum(a * b for a, b in zip(q, v)) for i, v in zip(shortlist, vectors[1:])}
    kw = [(chunks[i].id, float(scores[i])) for i in shortlist]
    vec = sorted(sims.items(), key=lambda x: -x[1])
    fused = rrf(vec, kw)
    by_id = {c.id: c for c in chunks}
    top = sorted(fused, key=lambda cid: -fused[cid])[:k]
    return [Hit(by_id[c], fused[c], sims.get(c, 0.0), dict(kw).get(c, 0.0)) for c in top]


def web_hits(question: str) -> list[Hit]:
    return rank(question, gather(question))
