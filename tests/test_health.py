import httpx
from fastapi.testclient import TestClient

from app import api

client = TestClient(api.app)


def test_health_ok_when_model_present(monkeypatch):
    monkeypatch.setattr(api, "ollama_status", lambda: {"reachable": True, "models": ["qwen2.5:7b"], "llm_ready": True, "embed_ready": False})
    body = client.get("/health").json()
    assert body["status"] == "ok"
    assert "dataset_found" in body


def test_health_degraded_when_ollama_down(monkeypatch):
    monkeypatch.setattr(api, "ollama_status", lambda: {"reachable": False, "error": "ConnectError", "models": []})
    assert client.get("/health").json()["status"] == "degraded"


def test_ollama_status_never_raises(monkeypatch):
    def boom(*a, **k):
        raise httpx.ConnectError("down")
    monkeypatch.setattr(api.httpx, "get", boom)
    status = api.ollama_status()
    assert status["reachable"] is False


def test_model_name_matching(monkeypatch):
    class Resp:
        def raise_for_status(self): pass
        def json(self): return {"models": [{"name": "llama3.2:3b"}, {"name": "bge-m3:latest"}]}
    monkeypatch.setattr(api.httpx, "get", lambda *a, **k: Resp())
    status = api.ollama_status()
    assert status["llm_ready"] and status["embed_ready"]


def test_ask_endpoint(monkeypatch, rows):
    monkeypatch.setattr(api, "register_rows", lambda: tuple(rows))
    body = client.post("/ask", json={"question": "When is GSTR-3B due?"}).json()
    assert body["matched"] and body["row_id"] == 6 and body["source"] == "register"
    assert client.post("/ask", json={"question": ""}).status_code == 422


def test_reload_rereads_register(monkeypatch, rows):
    calls = []
    monkeypatch.setattr(api, "load_rows", lambda engine: calls.append(1) or rows)
    monkeypatch.setattr(api, "get_engine", lambda url: None)
    api.register_rows.cache_clear()
    assert client.post("/reload").json()["rows"] == len(rows)
    assert client.post("/reload").json()["rows"] == len(rows)
    assert len(calls) == 2
    api.register_rows.cache_clear()


def test_ask_stream_endpoint(monkeypatch, rows):
    import json
    monkeypatch.setattr(api, "register_rows", lambda: tuple(rows))
    r = client.post("/ask/stream", json={"question": "When is GSTR-3B due?"})
    events = [json.loads(line) for line in r.text.splitlines() if line]
    assert events[0]["type"] == "status" and events[-1]["type"] == "final"


def test_feedback_is_saved(monkeypatch, engine):
    from sqlalchemy import select
    from app.facts.db import feedback
    monkeypatch.setattr(api, "db_engine", lambda: engine)
    body = {"question": "q?", "answer": "a", "source": "documents", "sources": [{"title": "T"}], "rating": -1,
            "comment": "wrong date"}
    assert client.post("/feedback", json=body).json()["saved"]
    with engine.connect() as conn:
        row = conn.execute(select(feedback)).one()._mapping
    assert row["rating"] == -1 and row["comment"] == "wrong date" and row["reviewed"] == "new"
    assert client.post("/feedback", json={**body, "rating": 5}).status_code == 422


def test_question_longer_than_400_characters_is_refused():
    assert api.MAX_QUESTION == 400
    for path in ("/ask", "/ask/stream"):
        assert client.post(path, json={"question": "x" * 401}).status_code == 422


def test_source_pdfs_are_served_read_only():
    from fastapi.testclient import TestClient
    from app import api
    if not api.SOURCES_DIR.is_dir():
        return  # no knowledge files on this machine
    c = TestClient(api.app)
    name = next(p.name for p in api.SOURCES_DIR.iterdir() if p.is_file())
    assert c.get(f"/sources/{name}").status_code == 200
    assert c.get("/sources/../../facts.db").status_code == 404


def test_ask_says_when_ollama_is_down(monkeypatch):
    import httpx
    from fastapi.testclient import TestClient

    from app import api

    def down(*a, **k):
        raise httpx.ConnectError("refused")
    monkeypatch.setattr(api, "route_question", down)
    monkeypatch.setattr(api, "register_rows", lambda: ())
    r = TestClient(api.app).post("/ask", json={"question": "When is GSTR-3B due?"})
    assert r.status_code == 503 and "Ollama" in r.json()["detail"]
