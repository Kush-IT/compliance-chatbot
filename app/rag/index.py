"""Build and load the knowledge index (S2-1): Chroma vectors from bge-m3, plus a BM25 keyword index.

Usage: python -m app.rag.index      (re-run after the knowledge files change)
"""
import re

import chromadb
from rank_bm25 import BM25Okapi

from app.config import settings
from app.rag.chunker import Chunk, chunk_dir
from app.rag.ollama import embed

COLLECTION = "knowledge"


def tokens(text: str) -> list[str]:
    """Words cut to 6 letters (so 'deposited' ~ 'deposit', 'deductors' ~ 'deductor'),
    plus joined neighbours so 'GSTR-3B' also matches 'gstr3b'."""
    words = re.findall(r"[a-z0-9]+", text.lower())
    return [w[:6] for w in words] + [a + b for a, b in zip(words, words[1:])]


def client():
    return chromadb.PersistentClient(path=str(settings.chroma_dir))


def build(batch: int = 16) -> int:
    chunks = chunk_dir(settings.knowledge_dir)
    if not chunks:
        raise SystemExit(f"No .md knowledge files in {settings.knowledge_dir}")
    db = client()
    if COLLECTION in [c.name for c in db.list_collections()]:
        db.delete_collection(COLLECTION)
    col = db.create_collection(COLLECTION, metadata={"hnsw:space": "cosine", "embed_model": settings.embed_model})
    for i in range(0, len(chunks), batch):
        part = chunks[i:i + batch]
        col.add(ids=[c.id for c in part], documents=[c.text for c in part],
                metadatas=[c.meta for c in part], embeddings=embed([c.text for c in part]))
    return len(chunks)


class KnowledgeIndex:
    """Loaded once per process: Chroma collection plus an in-memory BM25 over the same chunks."""

    def __init__(self):
        self.col = client().get_collection(COLLECTION)
        got = self.col.get(include=["documents", "metadatas"])
        self.chunks = [Chunk(i, d, m) for i, d, m in zip(got["ids"], got["documents"], got["metadatas"])]
        self.by_id = {c.id: c for c in self.chunks}
        self.bm25 = BM25Okapi([tokens(c.text + " " + c.meta.get("title", "")) for c in self.chunks])

    def vector_search(self, query: str, k: int) -> list[tuple[str, float]]:
        res = self.col.query(query_embeddings=embed([query]), n_results=min(k, len(self.chunks)))
        # Chroma returns cosine distance; similarity = 1 - distance.
        return [(i, 1 - d) for i, d in zip(res["ids"][0], res["distances"][0])]

    def keyword_search(self, query: str, k: int) -> list[tuple[str, float]]:
        scores = self.bm25.get_scores(tokens(query))
        ranked = sorted(range(len(scores)), key=lambda i: -scores[i])[:k]
        return [(self.chunks[i].id, float(scores[i])) for i in ranked if scores[i] > 0]


def main() -> None:
    n = build()
    print(f"Indexed {n} chunks from {settings.knowledge_dir} with {settings.embed_model}")


if __name__ == "__main__":
    main()
