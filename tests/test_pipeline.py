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


def _hit(doc, sim):
    from app.rag.chunker import Chunk
    from app.rag.retrieve import Hit
    return Hit(Chunk(doc + "#0", doc, {"doc": doc, "source": doc, "link": doc, "date": "x"}), 0.0, sim, 0.0)


def test_document_hits_mixes_saved_pages_with_preference(monkeypatch):
    from app.rag import retrieve
    from app.web import site_index
    kf = [_hit("gst_gstr-1.md", 0.711), _hit("gst_gstr-3b.md", 0.659)]
    web = [_hit("https://tutorial.gst.gov.in/GSTR_1.htm", 0.772), _hit("https://cbic-gst.gov.in/x.pdf", 0.70)]
    monkeypatch.setattr(retrieve, "search", lambda q, k=None, index=None: kf)
    monkeypatch.setattr(site_index, "get_site_index", lambda: type("I", (), {"search": lambda self, q, k=3: web})())
    monkeypatch.setattr(pipeline, "web_enabled", lambda: True)
    docs = [h.chunk.meta["doc"] for h in pipeline.document_hits("q")]
    # 0.711+0.08 > 0.772 > 0.659+0.08 > 0.70: knowledge file first, the better official page still gets in
    assert docs == ["gst_gstr-1.md", "https://tutorial.gst.gov.in/GSTR_1.htm", "gst_gstr-3b.md"]


def test_answer_citing_official_page_is_labelled_web(rows):
    from app.rag.answer import RagAnswer
    saved = []
    a = RagAnswer(True, "A taxpayer cannot file GSTR-1 before the end of the tax period [1].",
                  [{"n": 1, "doc": "https://tutorial.gst.gov.in/GSTR_1.htm", "title": "GSTR 1",
                    "link": "https://tutorial.gst.gov.in/GSTR_1.htm", "date": "fetched 2026-12-11"}])
    r = pipeline.ask("Can I file GSTR-1 early?", rows, rag_answer=lambda q: a, on_web_answer=lambda q, x: saved.append(q))
    assert r.source == "web" and saved == ["Can I file GSTR-1 early?"]
    events = list(pipeline.ask_stream("Can I file GSTR-1 early?", rows,
                                      rag_stream=lambda q: iter([{"type": "checked", "answer": a}])))
    assert events[-1]["source"] == "web" and events[-1]["note"] == pipeline.WEB_LABEL
