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
    assert all("fetched " in c.meta["date"] for c in chunks)


def test_rank_returns_top_passages():
    page = {"url": "https://gst.gov.in/a", "title": "GSTR-1",
            "text": "GSTR-1 is due on the 11th of the following month.\n" + "Unrelated text about weather.\n" * 40}
    chunks = web.passages(page)
    hits = web.rank("When is GSTR-1 due?", chunks, score_fn=lambda q, texts: [1.0 if "GSTR-1" in t else 0.1 for t in texts])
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


@pytest.mark.real_web_switch
def test_web_switch(monkeypatch):
    from dataclasses import replace
    from app.web import site_index
    monkeypatch.setattr(site_index, "has_pages", lambda: False)
    monkeypatch.setattr(pipeline, "settings", replace(pipeline.settings, brave_api_key="", web_fallback=True))
    assert not pipeline.web_enabled()                       # no saved pages, no key
    monkeypatch.setattr(site_index, "has_pages", lambda: True)
    assert pipeline.web_enabled()                           # saved pages are enough, no key needed
    monkeypatch.setattr(pipeline, "settings", replace(pipeline.settings, web_fallback=False))
    assert not pipeline.web_enabled()                       # WEB_FALLBACK=0 keeps it offline


def test_site_index_searches_saved_pages(tmp_path):
    import json
    from app.web.site_index import SiteIndex
    pages = [
        {"url": "https://tutorial.gst.gov.in/a", "title": "GSTR-1", "fetched": "2026-12-11",
         "text": "GSTR-1 is due on the 11th of the following month.\n" + "Other text.\n" * 30},
        {"url": "https://cbic-gst.gov.in/b", "title": "Rates", "fetched": "2026-12-10",
         "text": "Rate notification for cement and steel.\n" + "More rates.\n" * 30},
    ]
    for i, p in enumerate(pages):
        (tmp_path / f"{i}.json").write_text(json.dumps(p), encoding="utf-8")
    idx = SiteIndex(tmp_path)
    hits = idx.search("When is GSTR-1 due?", score_fn=lambda q, texts: [1.0 if "GSTR-1" in t else 0.1 for t in texts])
    assert idx.pages == 2 and hits[0].chunk.meta["link"] == "https://tutorial.gst.gov.in/a"
    assert hits[0].chunk.meta["date"] == "document date unknown; fetched 2026-12-11"


def test_crawler_scope_and_links():
    from app.web.crawl import in_scope, links_from
    scope = ["https://tutorial.gst.gov.in/userguide/"]
    assert in_scope("https://tutorial.gst.gov.in/userguide/returns/GSTR_1.htm", scope)
    assert not in_scope("https://tutorial.gst.gov.in/other/page.htm", scope)
    assert not in_scope("https://cleartax.in/userguide/x", scope)
    assert not in_scope("https://tutorial.gst.gov.in/userguide/img/logo.png", scope)
    links = links_from('<a href="GSTR3B.htm#top">x</a> <a href="http://tutorial.gst.gov.in/userguide/a.htm">y</a>',
                       "https://tutorial.gst.gov.in/userguide/returns/index.htm")
    assert links == ["https://tutorial.gst.gov.in/userguide/returns/GSTR3B.htm",
                     "https://tutorial.gst.gov.in/userguide/a.htm"]


def test_crawler_skips_hindi_and_draft_bills():
    from app.web.crawl import in_scope
    scope = ["https://cbic-gst.gov.in/"]
    assert not in_scope("https://cbic-gst.gov.in/pdf/NN-29-Hindi.pdf", scope)
    assert not in_scope("https://cbic-gst.gov.in/aces/Documents/CGST-bill-e.pdf", scope)
    assert in_scope("https://cbic-gst.gov.in/pdf/circular-238-32-2024-GST.pdf", scope)


def test_old_documents_are_left_out(tmp_path):
    import json
    from app.web.answer import doc_year, is_stale
    from app.web.site_index import SiteIndex
    old = {"url": "https://cbic-gst.gov.in/aces/Documents/faq-on-gst.pdf", "title": "faq-on-gst.pdf", "fetched": "2026-12-11",
           "text": "FAQs ON GOODS AND SERVICES TAX\n2nd Edition. 31st March, 2017\nCredit note within 30 days.\n" * 5}
    new = {"url": "https://cbic-gst.gov.in/pdf/circular-238-32-2024-GST.pdf", "title": "Circular 238", "fetched": "2026-12-11",
           "text": "Circular No. 238/32/2024-GST dated 15 October 2024\nCredit note rules.\n" * 5}
    assert doc_year(old) == 2017 and is_stale(old)
    assert doc_year(new) == 2024 and not is_stale(new)
    for i, p in enumerate((old, new)):
        (tmp_path / f"{i}.json").write_text(json.dumps(p), encoding="utf-8")
    idx = SiteIndex(tmp_path)
    assert idx.pages == 1 and idx.stale == 1
    assert all("2024" in c.meta["date"] for c in idx.chunks)


def test_crawler_skips_wordpress_code_files():
    from app.web.crawl import in_scope
    scope = ["https://www.epfo.gov.in/"]
    assert not in_scope("https://www.epfo.gov.in/wp-content/plugins/add-search/x.js", scope)
    assert not in_scope("https://www.epfo.gov.in/wp-content/themes/epfo-child/style.css", scope)
    assert in_scope("https://www.epfo.gov.in/wp-content/uploads/2026/06/circular.pdf", scope)
