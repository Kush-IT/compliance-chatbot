"""FastAPI app: /health, /ask (register first, then the knowledge files) and /reload."""
from functools import lru_cache

import httpx
from fastapi import FastAPI
from pydantic import BaseModel, Field

from app.config import settings
from app.pipeline import ask as route_question
from app.facts.db import get_engine, load_rows

app = FastAPI(title="Compliance chatbot", version="0.1.0")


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
    register_rows.cache_clear()
    return {"rows": len(register_rows())}


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=500)


@app.post("/ask")
def ask(q: Question) -> dict:
    rows = list(register_rows())
    r = route_question(q.question, rows)
    return {"matched": r.source != "none", "answer": r.text, "source": r.source,
            "citations": r.citations, **r.detail}
