import httpx
from fastapi.testclient import TestClient

from app import api

client = TestClient(api.app)


def test_health_ok_when_model_present(monkeypatch):
    monkeypatch.setattr(api, "ollama_status", lambda: {"reachable": True, "models": ["llama3.2:3b"], "llm_ready": True, "embed_ready": False})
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
    assert client.post("/reload").json() == {"rows": len(rows)}
    assert client.post("/reload").json() == {"rows": len(rows)}
    assert len(calls) == 2
    api.register_rows.cache_clear()
