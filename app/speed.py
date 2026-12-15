"""S7-1: speed on a memory-bound laptop. Reading the prompt is the slowest step (30-60 tokens/s), so passages are
trimmed to the part that matches the question; repeated questions reuse the checked answer; and the server loads
everything once at start-up instead of on the first question."""
import json
import re
import threading
import time
from collections import OrderedDict
from datetime import date

from app.rag.chunker import Chunk
from app.rag.retrieve import Hit

TRIM_OVER = 900    # passages longer than this are trimmed (law sections go up to 1,400 characters)
WINDOW = 800       # characters kept, in whole lines, around the lines that match the question
CACHE_SIZE = 200


def trim_hit(question: str, hit: Hit) -> Hit:
    """Keep the title line and the run of lines that shares the most topic words with the question.
    The model, the number check and the quote all see the same trimmed text."""
    from app.rag.quote import topic_words

    text = hit.chunk.text
    if len(text) <= TRIM_OVER:
        return hit
    title, *lines = text.splitlines()
    asked = topic_words(question)
    score = [len(asked & topic_words(x)) for x in lines]
    best, best_span = -1, (0, 0)
    for start in range(len(lines)):
        size, total, end = 0, 0, start
        while end < len(lines) and size + len(lines[end]) + 1 <= WINDOW:
            size += len(lines[end]) + 1
            total += score[end]
            end += 1
        if end == start:  # one very long line: keep it cut
            end = start + 1
        if total > best:
            best, best_span = total, (start, end)
    a, b = best_span
    kept = lines[a:b]
    if len("\n".join(kept)) > WINDOW + 200:
        kept = ["\n".join(kept)[:WINDOW]]
    body = (["[...]"] if a > 0 else []) + kept + (["[...]"] if b < len(lines) else [])
    trimmed = Chunk(hit.chunk.id, "\n".join([title] + body), dict(hit.chunk.meta))
    return Hit(trimmed, hit.score, hit.similarity, hit.keyword, hit.rerank)


# --- repeated questions -------------------------------------------------------------------------------------

_cache: "OrderedDict[str, dict]" = OrderedDict()
_lock = threading.Lock()


def cache_key(question: str) -> str:
    """Same words, same day ("this year" depends on the date)."""
    return f"{date.today().isoformat()}|{re.sub(r'[^a-z0-9/]+', ' ', question.lower()).strip()}"


def cached(question: str) -> dict | None:
    with _lock:
        hit = _cache.get(cache_key(question))
        if hit:
            _cache.move_to_end(cache_key(question))
        return hit


def remember(question: str, final: dict) -> None:
    if final.get("source") in ("clarify", None):
        return
    with _lock:
        _cache[cache_key(question)] = final
        while len(_cache) > CACHE_SIZE:
            _cache.popitem(last=False)


def forget_all() -> None:
    with _lock:
        _cache.clear()


# --- question log (masked), for tracking the 30-second target ------------------------------------------------

def log_question(question: str, source: str, seconds: float, cached: bool = False, folder=None,
                 timings: dict | None = None) -> None:
    """One JSON line per answered question in data/logs/questions-<date>.jsonl. Personal data is masked."""
    from datetime import datetime

    from app.config import REPO_DIR
    from app.privacy import mask

    folder = folder or REPO_DIR / "data" / "logs"
    folder.mkdir(parents=True, exist_ok=True)
    line = {"at": datetime.now().isoformat(timespec="seconds"), "question": mask(question), "source": source,
            "seconds": round(seconds, 1), "cached": cached}
    if timings and not cached:  # where the time went: retrieve, quote, write (the model), check ...
        line["timings"] = timings
    with (folder / f"questions-{date.today().isoformat()}.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")


def speed_summary(folder, days: list) -> dict | None:
    """Answer times from the question logs of the given days: count, median, 90th percentile, share within 30 s."""
    secs = []
    for d in days:
        f = folder / f"questions-{d.isoformat()}.jsonl"
        if f.exists():
            secs += [json.loads(x)["seconds"] for x in f.read_text(encoding="utf-8").splitlines()
                     if x.strip() and not json.loads(x).get("cached")]
    if not secs:
        return None
    secs.sort()
    pick = lambda q: secs[min(len(secs) - 1, int(q * len(secs)))]
    return {"count": len(secs), "median": pick(0.5), "p90": pick(0.9),
            "within_30s": round(100 * sum(x <= 30 for x in secs) / len(secs))}


# --- warm-up --------------------------------------------------------------------------------------------------

def warm_up(log=print) -> dict:
    """Load indexes, reranker and both models, and let Ollama cache the fixed system prompt."""
    from app import pipeline
    from app.rag import answer as rag
    from app.rag import rerank
    from app.rag.ollama import chat
    from app.rag.retrieve import search

    took, start = {}, time.time()
    for name, step in [("knowledge index + embeddings", lambda: search("GSTR-3B due date", 3)),
                       ("official pages", lambda: pipeline.web_enabled() and __import__(
                           "app.web.site_index", fromlist=["x"]).get_site_index()),
                       ("laws", lambda: pipeline.laws_enabled() and __import__(
                           "app.laws.index", fromlist=["x"]).get_law_index()),
                       ("reranker", lambda: rerank.scores("warm up", ["warm up"])),
                       ("language model", lambda: chat(rag.SYSTEM, "Sources:\n\n[1] x\nx\n\nQuestion: x\nAnswer:", max_tokens=1))]:
        t = time.time()
        try:
            step()
            took[name] = round(time.time() - t, 1)
        except Exception as exc:  # warm-up must never stop the server
            took[name] = f"failed: {type(exc).__name__}"
    log(f"Warm-up done in {time.time() - start:.0f} s: {took}")
    return took
