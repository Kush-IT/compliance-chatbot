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


def official_hits(question: str):
    """Saved official pages first (no key, works offline); Brave live search only if that finds nothing."""
    from app.web.site_index import get_site_index

    hits = get_site_index().search(question)
    if not rag.passes_gate(hits) and settings.brave_api_key:
        from app.web.answer import web_hits

        hits = web_hits(question)
    return hits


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


def register_is_enough(question: str, reg) -> bool:
    return reg.matched and bool(DEADLINE_WORDS.search(question)) and (reg.form_hit or reg.score >= STRONG_SCORE)


def ask(question: str, rows: list[dict], rag_answer=rag.answer, web=None, on_web_answer=None) -> Reply:
    reg = answer_question(question, rows) if rows else None
    if reg and register_is_enough(question, reg):
        return Reply("register", reg.text, reg.citations, {"row_id": reg.row_id, "related": reg.related})
    doc = rag_answer(question)
    if doc.found:
        return Reply("documents", rag.render(doc), [s["link"] for s in doc.sources], {"sources": doc.sources})
    web = web or (web_answer if web_enabled() else None)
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


def ask_stream(question: str, rows: list[dict], rag_stream=rag.answer_stream, web=None, on_web_answer=None):
    """Same routing as ask(), as a stream of JSON-ready events for the chat page:
    status -> (draft pieces, documents only) -> final. Only the final event is a checked answer."""
    yield {"type": "status", "text": "Checking the compliance register"}
    reg = answer_question(question, rows) if rows else None
    if reg and register_is_enough(question, reg):
        yield _final("register", reg.text, _register_sources(reg, rows), row_id=reg.row_id)
        return
    yield {"type": "status", "text": "Searching the documents (about a minute on this laptop)"}
    doc = None
    for event in rag_stream(question):
        if event["type"] == "draft":
            yield event
        else:
            doc = event["answer"]
    if doc.found:
        yield _final("documents", doc.text, doc.sources)
        return
    web = web or (web_stream if web_enabled() else None)
    if web:
        yield {"type": "status", "text": "Not in the documents; searching saved official government pages"}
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
