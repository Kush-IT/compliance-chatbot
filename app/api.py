"""FastAPI app: /health, /ask, /ask/stream, /feedback, /reload, /review/*, and the chat page at /."""
import json
import time
from functools import lru_cache
from pathlib import Path
from typing import Literal

import httpx
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import insert
from pydantic import BaseModel, Field

from app.config import settings
from app.pipeline import ask as route_question
from app.pipeline import ask_stream
from app.facts.db import feedback, get_engine, load_rows, web_review
from app.privacy import install_log_masking, mask
from app.speed import log_question

app = FastAPI(title="Compliance chatbot", version="1.0.0")


@app.on_event("startup")
def warm_up_in_background() -> None:
    """S7-1: load indexes and models while the page opens, so the first question is not slow. WARMUP=0 turns it off."""
    import os
    import threading

    install_log_masking()
    if os.getenv("WARMUP", "1") != "0":
        from app.speed import warm_up

        threading.Thread(target=warm_up, daemon=True).start()


def ollama_status() -> dict:
    """Ask the local Ollama server which models it has. Never raises."""
    try:
        r = httpx.get(f"{settings.ollama_url}/api/tags", timeout=3)
        r.raise_for_status()
        names = [m["name"] for m in r.json().get("models", [])]
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        return {"reachable": False, "error": type(exc).__name__, "models": []}

    def has(model: str) -> bool:
        return any(n == model or n.startswith(model + ":") for n in names)

    return {
        "reachable": True,
        "models": names,
        "llm_ready": has(settings.llm_model),
        "embed_ready": has(settings.embed_model),
    }


@app.get("/health")
def health() -> dict:
    ollama = ollama_status()
    ok = ollama["reachable"] and ollama.get("llm_ready", False)
    return {
        "status": "ok" if ok else "degraded",
        "ollama": ollama,
        "dataset_dir": str(settings.dataset_dir),
        "dataset_found": settings.dataset_dir.is_dir(),
    }


@lru_cache(maxsize=1)
def register_rows() -> tuple[dict, ...]:
    """Register rows, loaded once. Re-import and restart the server after the register changes."""
    return tuple(load_rows(get_engine(settings.database_url)))


@app.post("/reload")
def reload_register() -> dict:
    """Re-read the register: import a new register file, then call this instead of restarting."""
    from app.web.site_index import get_site_index

    from app.speed import forget_all

    register_rows.cache_clear()
    get_site_index.cache_clear()
    forget_all()  # saved answers may be out of date
    return {"rows": len(register_rows()), "official_pages": get_site_index().pages}


MAX_QUESTION = 400  # characters (room for two or three questions); the page enforces the same limit


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=MAX_QUESTION)


@app.post("/ask")
def ask(q: Question) -> dict:
    rows = list(register_rows())
    started = time.time()
    try:
        r = route_question(q.question, rows, on_web_answer=save_for_review)
    except httpx.HTTPError:
        from fastapi import HTTPException

        raise HTTPException(503, "The local model (Ollama) is not reachable. Start Ollama and try again.") from None
    log_question(q.question, r.source, time.time() - started, timings=r.detail.get("timings"))
    return {"matched": r.source != "none", "answer": r.text, "source": r.source,
            "citations": r.citations, **r.detail}


def save_for_review(question: str, live) -> None:
    """Queue a live-website answer for the expert (see scripts/export_feedback.py)."""
    with db_engine().begin() as conn:
        conn.execute(insert(web_review).values(
            question=mask(question), answer=live.text,
            sources=json.dumps(live.sources, ensure_ascii=False),
            passages=json.dumps(live.passages, ensure_ascii=False),
        ))


@app.post("/ask/stream")
def ask_streaming(q: Question) -> StreamingResponse:
    """Newline-delimited JSON events: status, draft (unchecked text), then one final checked answer."""
    rows = list(register_rows())

    def events():
        started = time.time()
        try:
            for event in ask_stream(q.question, rows, on_web_answer=save_for_review):
                if event.get("type") == "final":
                    log_question(q.question, event["source"], time.time() - started, cached=bool(event.get("cached")),
                                 timings=event.get("timings"))
                yield json.dumps(event, ensure_ascii=False) + "\n"
        except httpx.HTTPError:
            yield json.dumps({"type": "error", "text": "The local model (Ollama) is not reachable. Start Ollama and try again."}) + "\n"

    return StreamingResponse(events(), media_type="application/x-ndjson")


class Rating(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    answer: str = Field(min_length=1, max_length=5000)
    source: Literal["register", "documents", "web", "none"]
    sources: list[dict] = Field(default_factory=list)
    rating: Literal[1, -1]
    comment: str | None = Field(default=None, max_length=1000)


@lru_cache(maxsize=1)
def db_engine():
    return get_engine(settings.database_url)


@app.post("/feedback")
def rate(r: Rating) -> dict:
    with db_engine().begin() as conn:
        new_id = conn.execute(insert(feedback).values(
            question=mask(r.question), answer=r.answer, source=r.source,
            sources=json.dumps(r.sources, ensure_ascii=False), rating=r.rating, comment=mask(r.comment),
        )).inserted_primary_key[0]
    return {"saved": True, "id": new_id}


# --- S6-2: expert review page (/#review). The server listens on 127.0.0.1 only, so only this laptop can reach it.

def _rows(table, *where, order=None, limit=200) -> list[dict]:
    from sqlalchemy import select

    q = select(table).where(*where).order_by(*(order or [table.c.id.desc()])).limit(limit)
    with db_engine().connect() as conn:
        return [{k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in r._mapping.items()}
                for r in conn.execute(q)]


@app.get("/review/items")
def review_items() -> dict:
    from app.facts.db import site_updates

    waiting = _rows(site_updates, site_updates.c.status == "new",
                    order=[site_updates.c.importance.desc().nulls_last(), site_updates.c.id.desc()], limit=1000)
    return {
        "updates": [u for u in waiting if u.get("importance") != 0],
        "routine": [u for u in waiting if u.get("importance") == 0],
        "decided": _rows(site_updates, site_updates.c.status != "new", order=[site_updates.c.reviewed_on.desc()], limit=20),
        "web_answers": _rows(web_review, web_review.c.status == "new"),
        "ratings": _rows(feedback, feedback.c.rating < 0, feedback.c.reviewed == "new"),
    }


class Decision(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=1000)
    action: Literal["approve", "reject"]
    note: str | None = Field(default=None, max_length=1000)


@app.post("/review/updates")
def decide_updates(d: Decision) -> dict:
    from app.web import review
    from app.web.site_index import get_site_index

    out = (review.approve if d.action == "approve" else review.reject)(db_engine(), d.ids, d.note)
    get_site_index.cache_clear()  # approved pages are searchable from the next question
    from app.speed import forget_all

    forget_all()
    return out


@app.get("/review/updates/{item_id}/text")
def update_text(item_id: int) -> dict:
    from fastapi import HTTPException
    from app.web.review import held_text

    page = held_text(db_engine(), item_id)
    if not page:
        raise HTTPException(404, "No saved copy for this item")
    return page


class Mark(BaseModel):
    id: int
    status: Literal["approved", "rejected", "correct", "wrong"]


@app.post("/review/web_answers")
def mark_web_answer(m: Mark) -> dict:
    from sqlalchemy import update

    with db_engine().begin() as conn:
        n = conn.execute(update(web_review).where(web_review.c.id == m.id).values(status=m.status)).rowcount
    return {"updated": n}


@app.post("/review/ratings")
def mark_rating(m: Mark) -> dict:
    from sqlalchemy import update

    with db_engine().begin() as conn:
        n = conn.execute(update(feedback).where(feedback.c.id == m.id).values(reviewed=m.status)).rowcount
    return {"updated": n}


@app.get("/review/weekly")
def weekly_report() -> dict:
    from app.web.weekly import build

    return {"markdown": build(db_engine())}


# Source documents the knowledge files link to as "sources/<file>" (PDFs supplied for the dataset). Read-only.
SOURCES_DIR = settings.knowledge_dir.parent / "sources"
if SOURCES_DIR.is_dir():
    app.mount("/sources", StaticFiles(directory=SOURCES_DIR), name="sources")

# The built chat page (web/dist). Mounted last so the API routes above take priority.
WEB_DIST = Path(__file__).resolve().parents[1] / "web" / "dist"
if WEB_DIST.is_dir():
    app.mount("/", StaticFiles(directory=WEB_DIST, html=True), name="web")
