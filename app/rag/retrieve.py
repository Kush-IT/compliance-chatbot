"""Hybrid retrieval: BM25 keywords + bge-m3 vectors, merged with reciprocal rank fusion (RRF)."""
from dataclasses import dataclass
from functools import lru_cache

from app.config import settings
from app.rag.chunker import Chunk
from app.rag.index import KnowledgeIndex

RRF_K = 60
CANDIDATES = 10


@dataclass
class Hit:
    chunk: Chunk
    score: float          # RRF score
    similarity: float     # best cosine similarity from the vector search (0 if not found there)
    keyword: float        # BM25 score (0 if not found there)
    rerank: float | None = None  # cross-encoder relevance 0..1, when reranked


@lru_cache(maxsize=1)
def get_index() -> KnowledgeIndex:
    return KnowledgeIndex()


def rrf(*rankings: list[tuple[str, float]]) -> dict[str, float]:
    fused: dict[str, float] = {}
    for ranking in rankings:
        for rank, (cid, _) in enumerate(ranking):
            fused[cid] = fused.get(cid, 0.0) + 1 / (RRF_K + rank + 1)
    return fused


def search(query: str, k: int | None = None, index: KnowledgeIndex | None = None) -> list[Hit]:
    index = index or get_index()
    vec = index.vector_search(query, CANDIDATES)
    kw = index.keyword_search(query, CANDIDATES)
    sims, kws = dict(vec), dict(kw)
    fused = rrf(vec, kw)
    top = sorted(fused, key=lambda cid: -fused[cid])[: k or settings.top_k]
    return [Hit(index.by_id[c], fused[c], sims.get(c, 0.0), kws.get(c, 0.0)) for c in top]
