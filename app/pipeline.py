"""Route a question: the register for due dates and penalties, the knowledge files for the rest.

Register answers are exact and instant, so they win when the question is clearly about a deadline
or a penalty for a known form. Everything else goes to retrieval + Llama. If the documents have
nothing, a weaker register match is still offered rather than nothing.
"""
import re
from dataclasses import dataclass, field

from app.facts.answer import answer_question
from app.rag import answer as rag

DEADLINE_WORDS = re.compile(r"\b(due|deadline|last date|when|late fee|penalty|penalties|fine)\b", re.I)
STRONG_SCORE = 4


@dataclass
class Reply:
    source: str  # "register", "documents" or "none"
    text: str
    citations: list = field(default_factory=list)
    detail: dict = field(default_factory=dict)


def register_is_enough(question: str, reg) -> bool:
    return reg.matched and bool(DEADLINE_WORDS.search(question)) and (reg.form_hit or reg.score >= STRONG_SCORE)


def ask(question: str, rows: list[dict], rag_answer=rag.answer) -> Reply:
    reg = answer_question(question, rows) if rows else None
    if reg and register_is_enough(question, reg):
        return Reply("register", reg.text, reg.citations, {"row_id": reg.row_id, "related": reg.related})
    doc = rag_answer(question)
    if doc.found:
        return Reply("documents", rag.render(doc), [s["link"] for s in doc.sources], {"sources": doc.sources})
    if reg and reg.matched:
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


def ask_stream(question: str, rows: list[dict], rag_stream=rag.answer_stream):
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
    elif reg and reg.matched:
        yield _final("register", "Not in the knowledge files; closest register entry:\n" + reg.text,
                     _register_sources(reg, rows), row_id=reg.row_id, reason=doc.reason)
    else:
        yield _final("none", doc.text, [], reason=doc.reason)
