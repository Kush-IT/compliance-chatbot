import pytest

from app import pipeline
from app.rag.answer import NOT_FOUND_TEXT, RagAnswer
from app.web import answer as web
from app.web.official import html_to_text, is_official


@pytest.mark.parametrize("url,ok", [
    ("https://cbic-gst.gov.in/x.pdf", True),
    ("https://www.incometax.gov.in/iec/foportal/x", True),
    ("https://tutorial.gst.gov.in/userguide/returns/GSTR3B.htm", True),
    ("http://cbic-gst.gov.in/x", False),             # not https
    ("https://cleartax.in/gst", False),               # not official
    ("https://gst.gov.in.evil.com/x", False),         # look-alike host
    ("https://fakegst.gov.in/x", False),              # not in the allowlist
    ("https://randomstate.gov.in/x", False),          # .gov.in but not allowlisted
])
def test_only_allowlisted_official_sites(url, ok):
    assert is_official(url) is ok


def test_html_to_text_drops_scripts_and_keeps_title():
    title, text = html_to_text("<html><head><title>GSTR-1 FAQ</title><script>x=1</script></head>"
                               "<body><nav>Menu</nav><p>Due on the 11th.</p></body></html>")
    assert title == "GSTR-1 FAQ" and text == "Due on the 11th."


def test_gather_skips_pages_that_fail_and_caps_pages():
    results = [{"url": f"https://gst.gov.in/{i}"} for i in range(6)]
    pages = {f"https://gst.gov.in/{i}": {"url": f"https://gst.gov.in/{i}", "title": f"P{i}", "text": "line\n" * 50}
             for i in (1, 2, 3, 4)}
    chunks = web.gather("q", search=lambda q: results, fetch=lambda u: pages.get(u))
    assert {c.meta["link"] for c in chunks} == {"https://gst.gov.in/1", "https://gst.gov.in/2", "https://gst.gov.in/3"}
    assert all(c.meta["date"].startswith("fetched ") for c in chunks)


def test_rank_returns_top_passages():
    page = {"url": "https://gst.gov.in/a", "title": "GSTR-1",
            "text": "GSTR-1 is due on the 11th of the following month.\n" + "Unrelated text about weather.\n" * 40}
    chunks = web.passages(page)
    hits = web.rank("When is GSTR-1 due?", chunks, embed_fn=lambda texts: [[1.0, 0.0]] * len(texts))
    assert hits and "11th" in hits[0].chunk.text


def _live(found):
    sources = [{"n": 1, "title": "GST portal", "link": "https://gst.gov.in/a", "date": "fetched 2026-12-11"}]
    return lambda q: iter([{"type": "draft", "text": "x"},
                           {"type": "checked", "answer": RagAnswer(found, "Due on the 11th [1]." if found else NOT_FOUND_TEXT,
                                                                   sources if found else [])}])


def _no_docs(q):
    yield {"type": "checked", "answer": RagAnswer(False, NOT_FOUND_TEXT, reason="model said not found")}


def test_web_answer_used_when_documents_have_nothing(rows):
    saved = []
    events = list(pipeline.ask_stream("What is the e-invoice IRP list?", rows, rag_stream=_no_docs,
                                      web=_live(True), on_web_answer=lambda q, a: saved.append(q)))
    final = events[-1]
    assert final["source"] == "web" and final["note"] == pipeline.WEB_LABEL
    assert {"type": "draft_reset"} in events and saved == ["What is the e-invoice IRP list?"]


def test_web_not_found_falls_through(rows):
    events = list(pipeline.ask_stream("What is the capital of France?", rows, rag_stream=_no_docs, web=_live(False)))
    assert events[-1]["source"] == "none"


def test_web_off_without_key(monkeypatch):
    from dataclasses import replace
    monkeypatch.setattr(pipeline, "settings", replace(pipeline.settings, brave_api_key=""))
    assert not pipeline.web_enabled()
    monkeypatch.setattr(pipeline, "settings", replace(pipeline.settings, brave_api_key="k", web_fallback=True))
    assert pipeline.web_enabled()
