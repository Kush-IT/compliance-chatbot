"""Route a question: the register for due dates and penalties, the knowledge files for the rest.

Register answers are exact and instant, so they win when the question is clearly about a deadline
or a penalty for a known form. Everything else goes to retrieval + Llama. If the documents have
nothing, a weaker register match is still offered rather than nothing.
"""
import re
from dataclasses import dataclass, field

import httpx

from app.config import settings
from app.facts.answer import answer_question
from app.rag import answer as rag
from app.rag.answer import NOT_FOUND_TEXT, RagAnswer

WEB_LABEL = "From an official government website; not yet reviewed by the expert."


def web_enabled() -> bool:
    from app.web.site_index import has_pages

    return settings.web_fallback and (has_pages() or bool(settings.brave_api_key))


def live_search_enabled() -> bool:
    return settings.web_fallback and bool(settings.brave_api_key)


KNOWLEDGE_BOOST = 0.04  # reviewed knowledge files win close calls: 67/67 in the top 3 from 0.04 up (eval 11 Dec 2026)


def is_web_source(src: dict) -> bool:
    return str(src.get("doc") or "").startswith("https://")


def laws_enabled() -> bool:
    from app.laws.index import has_laws

    return settings.laws and has_laws()


def ranked_pool(question: str) -> list:
    """Every candidate passage, best first: the knowledge files (hybrid search), the saved official pages and the
    Acts/Rules (keyword shortlist + reranker). One cross-encoder scores them all; knowledge files get a head start."""
    from app.rag import rerank
    from app.rag.retrieve import search

    kf = search(question, 5)
    pool = list(kf)
    if web_enabled():
        from app.web.site_index import get_site_index

        pool += get_site_index().search(question, 5)
    if laws_enabled():
        from app.laws.index import get_law_index

        pool += get_law_index().search(question, 5)
    if len(pool) == len(kf):
        return kf  # nothing else to compare with: keep the plain knowledge-file order
    for h, s in zip(kf, rerank.scores(question, [h.chunk.text for h in kf])):
        h.rerank = s
    kf_ids = {h.chunk.id for h in kf}
    named = {d.file for d in named_laws(question)}

    def score(h) -> float:  # head start: reviewed knowledge files, and the law the question names
        bonus = KNOWLEDGE_BOOST if h.chunk.id in kf_ids or h.chunk.meta.get("doc") in named else 0.0
        return (h.rerank or 0.0) + bonus

    return sorted(pool, key=lambda h: -score(h))


def document_hits(question: str, k: int = 3, embed_fn=None):
    """The k passages the model will see. Passages picked by the reranker get their bge-m3 similarity too,
    so the same "is anything relevant at all" gate applies to every source."""
    hits = ranked_pool(question)[:k]
    missing = [h for h in hits if not h.similarity]
    if missing:
        from app.rag.ollama import embed

        vectors = (embed_fn or embed)([question] + [h.chunk.text for h in missing])
        for h, v in zip(missing, vectors[1:]):
            h.similarity = sum(a * b for a, b in zip(vectors[0], v))
    return hits


def doc_answer(question: str) -> RagAnswer:
    return rag.answer(question, hits=document_hits(question))


def doc_stream(question: str):
    yield from rag.answer_stream(question, hits=document_hits(question))


def official_hits(question: str):
    """Brave live search of the official sites (only with a key); the saved pages are already in document_hits."""
    from app.web.answer import web_hits

    return web_hits(question)


def web_stream(question: str):
    """Answer events from official website pages; same checks as the knowledge files."""
    try:
        hits = official_hits(question)
    except httpx.HTTPError as exc:
        yield {"type": "checked", "answer": RagAnswer(False, NOT_FOUND_TEXT, reason=f"web search failed: {type(exc).__name__}")}
        return
    yield from rag.answer_stream(question, hits=hits)


def web_answer(question: str) -> RagAnswer:
    result = None
    for event in web_stream(question):
        if event["type"] == "checked":
            result = event["answer"]
    return result

DEADLINE_WORDS = re.compile(r"\b(due|deadline|last date|when|late fee|penalty|penalties|fine)\b", re.I)
STRONG_SCORE = 4


@dataclass
class Reply:
    source: str  # "register", "documents", "web" or "none"
    text: str
    citations: list = field(default_factory=list)
    detail: dict = field(default_factory=dict)


def register_is_close(reg) -> bool:
    """Good enough to offer as "closest register entry": names the form or two words of the obligation."""
    return bool(reg and reg.matched and (reg.form_hit or reg.name_hits >= 2))


def named_laws(question: str) -> list:
    """Laws the question names, e.g. "under the Code on Wages" (from the law catalog's aliases)."""
    from app.laws.catalog import CATALOG

    q = question.lower()
    return [d for d in CATALOG if d.include and any(a in q for a in d.aliases)]


def register_is_enough(question: str, reg, rows: list[dict] | None = None) -> bool:
    if not (reg.matched and DEADLINE_WORDS.search(question) and (reg.form_hit or reg.score >= STRONG_SCORE)):
        return False
    laws = named_laws(question)
    if laws and rows is not None:  # "under the Code on Wages ..." must not be answered from an EPF register row
        row = next((r for r in rows if r["id"] == reg.row_id), {})
        text = " ".join(str(row.get(k) or "") for k in ("act", "compliance", "law_section", "form")).lower()
        return any(a in text for d in laws for a in d.aliases)
    return True


def ask(question: str, rows: list[dict], rag_answer=doc_answer, web=None, on_web_answer=None) -> Reply:
    reg = answer_question(question, rows) if rows else None
    if reg and register_is_enough(question, reg, rows):
        return Reply("register", reg.text, reg.citations, {"row_id": reg.row_id, "related": reg.related})
    doc = rag_answer(question)
    if doc.found and any(is_web_source(s) for s in doc.sources):
        if on_web_answer:
            on_web_answer(question, doc)
        return Reply("web", rag.render(doc).replace("Draft dataset", WEB_LABEL + " Draft"),
                     [s["link"] for s in doc.sources], {"sources": doc.sources})
    if doc.found:
        return Reply("documents", rag.render(doc), [s["link"] for s in doc.sources], {"sources": doc.sources})
    web = web or (web_answer if live_search_enabled() else None)
    if web:
        live = web(question)
        if live.found:
            if on_web_answer:
                on_web_answer(question, live)
            return Reply("web", rag.render(live).replace("Draft dataset", WEB_LABEL + " Draft"),
                         [s["link"] for s in live.sources], {"sources": live.sources})
    if register_is_close(reg):
        return Reply("register", "Not in the knowledge files; closest register entry:\n" + reg.text,
                     reg.citations, {"row_id": reg.row_id, "rag_reason": doc.reason})
    return Reply("none", doc.text, [], {"rag_reason": doc.reason})


def _register_sources(reg, rows: list[dict]) -> list[dict]:
    row = next((r for r in rows if r["id"] == reg.row_id), None)
    if not row:
        return []
    until = row.get("valid_until")
    as_of = "; ".join(x for x in (
        f"in force: {row['effective_from']}" if row.get("effective_from") else "",
        f"valid until: {until}" if until and until.lower() != "until changed" else "",
    ) if x)
    return [{"n": 1, "title": f"Compliance register #{row['id']}" + (f", {row['law_section']}" if row.get("law_section") else ""),
             "link": row.get("official_link"), "as_of": as_of or None}]


def _final(source: str, text: str, sources: list[dict], **extra) -> dict:
    return {"type": "final", "source": source, "answer": text, "sources": sources, **extra}


def ask_stream(question: str, rows: list[dict], rag_stream=doc_stream, web=None, on_web_answer=None):
    """Same routing as ask(), as a stream of JSON-ready events for the chat page:
    status -> (draft pieces, documents only) -> final. Only the final event is a checked answer."""
    yield {"type": "status", "text": "Checking the compliance register"}
    reg = answer_question(question, rows) if rows else None
    if reg and register_is_enough(question, reg, rows):
        yield _final("register", reg.text, _register_sources(reg, rows), row_id=reg.row_id)
        return
    yield {"type": "status", "text": "Searching the documents and saved official pages (about a minute on this laptop)"}
    doc = None
    for event in rag_stream(question):
        if event["type"] == "draft":
            yield event
        else:
            doc = event["answer"]
    if doc.found and any(is_web_source(s) for s in doc.sources):
        if on_web_answer:
            on_web_answer(question, doc)
        yield _final("web", doc.text, doc.sources, note=WEB_LABEL)
        return
    if doc.found:
        yield _final("documents", doc.text, doc.sources)
        return
    web = web or (web_stream if live_search_enabled() else None)
    if web:
        yield {"type": "status", "text": "Not in the documents; searching official government websites live"}
        yield {"type": "draft_reset"}
        live = None
        for event in web(question):
            if event["type"] == "draft":
                yield event
            else:
                live = event["answer"]
        if live and live.found:
            if on_web_answer:
                on_web_answer(question, live)
            yield _final("web", live.text, live.sources, note=WEB_LABEL)
            return
    if register_is_close(reg):
        yield _final("register", "Not in the knowledge files; closest register entry:\n" + reg.text,
                     _register_sources(reg, rows), row_id=reg.row_id, reason=doc.reason)
    else:
        yield _final("none", doc.text, [], reason=doc.reason)
