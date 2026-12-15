from app import pipeline
from app.not_found import not_found_reply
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
    r = pipeline.ask("Tell me about financial statements", rows, rag_answer=_rag(False))
    assert r.source == "register" and r.text.startswith("Not in the knowledge files")


def test_state_dependent_question_asks_for_the_state(rows):
    r = pipeline.ask("Tell me about professional tax", rows, rag_answer=_rag(False))
    assert r.source == "clarify" and "Which State" in r.text and r.detail["options"][0]["append"] == " in Maharashtra"


def test_nothing_found(rows):
    r = pipeline.ask("What is the capital of France?", rows, rag_answer=_rag(False))
    assert r.source == "none" and r.text == not_found_reply("What is the capital of France?")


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
    assert events[-1]["source"] == "none" and events[-1]["answer"] == not_found_reply("What is the capital of France?")


def test_no_irrelevant_register_fallback(rows):
    # "GST" alone must not pull up an unrelated register row.
    r = pipeline.ask("What is the GST rate on mobile phones?", rows, rag_answer=_rag(False))
    assert r.source == "none"


def _hit(doc, sim):
    from app.rag.chunker import Chunk
    from app.rag.retrieve import Hit
    return Hit(Chunk(doc + "#0", doc, {"doc": doc, "source": doc, "link": doc, "date": "x"}), 0.0, sim, 0.0)


def test_ranked_pool_reranks_all_sources_with_knowledge_head_start(monkeypatch):
    from app.rag import rerank, retrieve
    from app.web import site_index
    from app.laws import index as law_index
    kf = [_hit("gst_gstr-1.md", 0.71), _hit("gst_gstr-3b.md", 0.66)]
    web = [_hit("https://tutorial.gst.gov.in/GSTR_1.htm", 0.0)]
    law = [_hit("CGST Act s.37", 0.0)]
    web[0].rerank, law[0].rerank = 0.95, 0.80
    kf_scores = {"gst_gstr-1.md#0": 0.90, "gst_gstr-3b.md#0": 0.50}
    monkeypatch.setattr(retrieve, "search", lambda q, k=None, index=None: kf)
    monkeypatch.setattr(rerank, "scores", lambda q, texts: [kf_scores[h.chunk.id] for h in kf])
    monkeypatch.setattr(site_index, "get_site_index", lambda: type("I", (), {"search": lambda self, q, k=3: web})())
    monkeypatch.setattr(law_index, "get_law_index", lambda: type("L", (), {"search": lambda self, q, k=5, regime=None: law})())
    monkeypatch.setattr(pipeline, "web_enabled", lambda: True)
    monkeypatch.setattr(pipeline, "laws_enabled", lambda: True)
    docs = [h.chunk.meta["doc"] for h in pipeline.ranked_pool("q")]
    # 0.95 > 0.90+0.04 > 0.80 > 0.50+0.04
    assert docs == ["https://tutorial.gst.gov.in/GSTR_1.htm", "gst_gstr-1.md", "CGST Act s.37", "gst_gstr-3b.md"]
    calls = []
    embed = lambda texts: calls.append(len(texts)) or [[1.0, 0.0]] * (len(texts) - 1) + [[0.6, 0.8]]
    hits = pipeline.document_hits("q", embed_fn=embed)
    assert calls == [] and [round(h.similarity, 2) for h in hits] == [0.0, 0.71, 0.0]  # 0.71 already passes the gate
    kf[0].similarity = 0.3  # nothing passes yet: embed reranked passages best first, stop at the first that passes
    hits = pipeline.document_hits("q", embed_fn=lambda texts: calls.append(len(texts)) or [[1.0, 0.0]] + [[0.6, 0.8]] * (len(texts) - 1))
    assert calls == [2] and [round(h.similarity, 2) for h in hits] == [0.6, 0.3, 0.0]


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


def test_register_does_not_answer_for_another_named_law(rows):
    reg = type("R", (), {"matched": True, "score": 9, "form_hit": True, "row_id": rows[0]["id"]})()
    assert pipeline.register_is_enough("When is it due?", reg, rows)
    assert not pipeline.register_is_enough("Under the Code on Wages, when must wages be paid?", reg, rows)


def test_register_does_not_answer_for_a_notification_it_does_not_cite(rows):
    reg = pipeline.answer_question("When is GSTR-3B late fee due under Notification 19/2021?", rows)
    assert not pipeline.register_is_enough("When is GSTR-3B late fee due under Notification 19/2021?", reg, rows)
    assert pipeline.register_is_enough("When is GSTR-3B late fee due?", reg, rows)


def test_on_topic_drops_passages_about_another_law():
    a, b = _hit("LLP rules", 0.6), _hit("EPF Scheme, 2026", 0.7)
    a.chunk.text, b.chunk.text = "LLP Act: Rs 100 a day", "Provident fund: five hundred rupees"
    assert pipeline.on_topic("late fee per day for LLP forms", [b, a]) == [a]
    assert pipeline.on_topic("late fee for GSTR-3B", [b, a]) == [b, a]        # no law named
    assert pipeline.on_topic("EPF and ESI rates", [b, a]) == [b, a]           # two laws named
    assert pipeline.on_topic("LLP audit limit", [b]) == [b]                   # nothing on topic: keep all
