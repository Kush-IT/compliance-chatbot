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


def _stream(found, text="From docs [1]."):
    def gen(q):
        yield {"type": "draft", "text": "From docs"}
        yield {"type": "checked", "answer": _rag(found, text)(q)}
    return gen


def test_stream_register_answer_has_one_final_event(rows):
    events = list(pipeline.ask_stream("When is GSTR-3B due?", rows))
    finals = [e for e in events if e["type"] == "final"]
    assert len(finals) == 1 and finals[0]["source"] == "register" and finals[0]["sources"]


def test_stream_documents_sends_drafts_then_checked_answer(rows):
    events = list(pipeline.ask_stream("Can I file a nil GSTR-3B return?", rows, rag_stream=_stream(True)))
    types = [e["type"] for e in events]
    assert "draft" in types and types[-1] == "final" and events[-1]["source"] == "documents"


def test_stream_failed_check_replaces_draft(rows):
    events = list(pipeline.ask_stream("What is the capital of France?", rows, rag_stream=_stream(False)))
    assert events[-1]["source"] == "none" and events[-1]["answer"] == NOT_FOUND_TEXT


def test_no_irrelevant_register_fallback(rows):
    # "GST" alone must not pull up an unrelated register row.
    r = pipeline.ask("What is the GST rate on mobile phones?", rows, rag_answer=_rag(False))
    assert r.source == "none"
