"""Cross-encoder reranker (FlashRank, ms-marco-MiniLM-L-12-v2, ~22 MB ONNX, CPU): scores how well a passage
answers the question. About 1 s for 30 passages on this laptop, against ~40 s to embed them with bge-m3."""
from functools import lru_cache

from app.config import REPO_DIR

MODEL = "ms-marco-MiniLM-L-12-v2"
MAX_TOKENS = 256


@lru_cache(maxsize=1)
def ranker():
    from flashrank import Ranker

    return Ranker(model_name=MODEL, cache_dir=str(REPO_DIR / "data" / "models"), max_length=MAX_TOKENS)


def scores(query: str, texts: list[str]) -> list[float]:
    """Relevance 0..1 for each text, in the same order."""
    if not texts:
        return []
    from flashrank import RerankRequest

    out = ranker().rerank(RerankRequest(query=query, passages=[{"id": i, "text": t} for i, t in enumerate(texts)]))
    by_id = {o["id"]: float(o["score"]) for o in out}
    return [by_id[i] for i in range(len(texts))]
