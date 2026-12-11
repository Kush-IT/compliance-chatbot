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
