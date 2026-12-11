"""Search the locally saved official pages (from app.web.crawl). No API key, no internet at question time."""
import json
from functools import lru_cache
from pathlib import Path

from rank_bm25 import BM25Plus

from app.rag.index import tokens
from app.rag.ollama import embed
from app.rag.retrieve import Hit
from app.web.answer import is_stale, keyword_shortlist, passages, rerank
from app.web.crawl import STORE


class SiteIndex:
    def __init__(self, store: Path = STORE):
        pages = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(store.glob("*.json"))] if store.is_dir() else []
        self.stale = sum(is_stale(p) for p in pages)
        pages = [p for p in pages if not is_stale(p)]  # out-of-date documents are never used for answers
        self.pages = len(pages)
        self.chunks = [c for page in pages for c in passages(page)]
        self.bm25 = BM25Plus([tokens(c.text) for c in self.chunks]) if self.chunks else None

    def search(self, question: str, k: int = 3, embed_fn=embed) -> list[Hit]:
        if not self.chunks:
            return []
        return rerank(question, keyword_shortlist(question, self.chunks, self.bm25), k, embed_fn)


@lru_cache(maxsize=1)
def get_site_index() -> SiteIndex:
    return SiteIndex()


def has_pages() -> bool:
    return STORE.is_dir() and any(STORE.glob("*.json"))
