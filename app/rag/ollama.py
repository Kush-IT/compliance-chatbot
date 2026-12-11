"""Thin client for the local Ollama server: embeddings and chat."""
import math

import httpx

from app.config import settings


def embed(texts: list[str], model: str | None = None) -> list[list[float]]:
    r = httpx.post(f"{settings.ollama_url}/api/embed",
                   json={"model": model or settings.embed_model, "input": texts, "keep_alive": "30m"},
                   timeout=600)
    r.raise_for_status()
    vectors = r.json()["embeddings"]
    return [[x / (math.sqrt(sum(v * v for v in vec)) or 1) for x in vec] for vec in vectors]


def chat(system: str, user: str, max_tokens: int = 220) -> str:
    r = httpx.post(f"{settings.ollama_url}/api/chat", json={
        "model": settings.llm_model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "stream": False,
        "keep_alive": "30m",
        "options": {"temperature": 0, "num_ctx": settings.num_ctx, "num_predict": max_tokens},
    }, timeout=900)
    r.raise_for_status()
    return r.json()["message"]["content"].strip()
