from app import pipeline
from app.rag.answer import NOT_FOUND_TEXT, RagAnswer


def _rag(found, text="From docs [1]."):
    return lambda q: RagAnswer(found, text if found else NOT_FOUND_TEXT,
                               [{"n": 1, "doc": "d", "title": "T", "link": "https://x", "date": "d"}] if found else [],
                               "" if found else "model said not found")


def test_deadline_question_uses_register(rows):
    def boom(q):
        raise AssertionError("documents should not be searched")
    assert pipeline.ask("When is GSTR-3B due?", rows, rag_answer=boom).source == "register"


def test_other_question_uses_documents(rows):
    r = pipeline.ask("Can I file a nil GSTR-3B return?", rows, rag_answer=_rag(True))
    assert r.source == "documents" and r.citations == ["https://x"]


def test_falls_back_to_register_when_documents_have_nothing(rows):
    r = pipeline.ask("Tell me about professional tax", rows, rag_answer=_rag(False))
    assert r.source == "register" and r.text.startswith("Not in the knowledge files")


def test_nothing_found(rows):
    r = pipeline.ask("What is the capital of France?", rows, rag_answer=_rag(False))
    assert r.source == "none" and r.text == NOT_FOUND_TEXT
