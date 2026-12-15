"""Answering a question: helpers for the LangGraph flow in app/flow.py, and its two entry points.

ask_stream() gives the chat page its events; ask() gives one checked Reply (the /ask endpoint, the CLI).
"""
import re
from dataclasses import dataclass, field

import httpx

from app.config import settings
from app.facts.answer import answer_question
from app.rag import answer as rag
from app.rag.answer import NOT_FOUND_TEXT, RagAnswer
from app.rag.ollama import chat_stream as llm_stream  # replaced in tests

WEB_LABEL = "From an official government website; not yet reviewed by the expert."
REVIEWED_LABEL = "From an official government website page the expert approved on {date}."


def web_label(sources: list[dict]) -> str | None:
    """The note for an answer that cites website pages: reviewed only if every cited page was approved (S6-2)."""
    web = [s for s in sources if is_web_source(s)]
    if not web:
        return None
    if all(s.get("reviewed") for s in web):
        return REVIEWED_LABEL.format(date=max(s["reviewed"] for s in web))
    return WEB_LABEL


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


def ranked_pool(question: str, regime: str | None = None) -> list:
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

        pool += get_law_index().search(question, 5, regime=regime)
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


def document_hits(question: str, k: int = 3, embed_fn=None, regime: str | None = None):
    """The k passages the model will see. Passages picked by the reranker get their bge-m3 similarity too,
    so the same "is anything relevant at all" gate applies to every source."""
    from app.speed import trim_hit

    hits = on_topic(question, ranked_pool(question, regime))[:k]
    # The gate needs only one passage at MIN_SIMILARITY: embed the others one by one, best first, and stop early.
    if not any(h.similarity >= rag.MIN_SIMILARITY for h in hits):
        from app.rag.ollama import embed

        embed_fn = embed_fn or embed
        q_vec = None
        for h in hits:
            if h.similarity:
                continue
            if q_vec is None:
                q_vec, vec = embed_fn([question, h.chunk.text])
            else:
                [vec] = embed_fn([h.chunk.text])
            h.similarity = sum(a * b for a, b in zip(q_vec, vec))
            if h.similarity >= rag.MIN_SIMILARITY:
                break
    return [trim_hit(question, h) for h in hits]


# A question that names one of these laws is answered only from passages about it, when there are any:
# "late fee per day for LLP forms" once got an EPF Scheme passage that also says "five hundred rupees".
TOPICS = {
    "llp": re.compile(r"\bllps?\b|limited liability partnership", re.I),
    "epf": re.compile(r"\bepfo?\b|provident fund", re.I),
    "esi": re.compile(r"\besic?\b|state insurance", re.I),
    "fema": re.compile(r"\bfema\b|foreign exchange management|\bfc-gpr\b|\bodi\b|\bfla\b", re.I),
}


def on_topic(question: str, hits: list) -> list:
    """Passages about the law the question names first, the others dropped; all of them if none is about it."""
    named = [rx for rx in TOPICS.values() if rx.search(question)]
    if len(named) != 1:  # none, or a question about two laws ("EPF and ESI rates"): leave the ranking alone
        return hits

    def about(h) -> bool:
        meta = h.chunk.meta
        return bool(named[0].search(" ".join(str(meta.get(k) or "") for k in ("source", "doc", "title")) + "\n"
                                    + h.chunk.text))

    kept = [h for h in hits if about(h)]
    return kept or hits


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

DEADLINE_WORDS = re.compile(r"\b(due|deadline|last date|when|late fee|penalty|penalties|fine|how many days|by when)\b", re.I)
STRONG_SCORE = 4


@dataclass
class Reply:
    source: str  # "register", "documents", "web" or "none"
    text: str
    citations: list = field(default_factory=list)
    detail: dict = field(default_factory=dict)


def register_is_close(reg, question: str = "", rows: list[dict] | None = None) -> bool:
    """Good enough to offer as "closest register entry": names the form or two words of the obligation.
    Not for a State topic ("minimum wage in Maharashtra") when the row is not about that State."""
    if not (reg and reg.matched and (reg.form_hit or reg.name_hits >= 2)):
        return False
    from app.regime import STATE_TOPICS, named_state

    state = named_state(question) if question and STATE_TOPICS.search(question) else None
    if state and rows is not None:
        row = next((r for r in rows if r["id"] == reg.row_id), {})
        where = " ".join(str(row.get(k) or "") for k in ("jurisdiction", "compliance", "applicability")).lower()
        return state.lower() in where
    return True


def named_regime(question: str) -> str | None:
    """The Income-tax Act a question names ("under the 1961 Act"), if exactly one."""
    from app.laws.catalog import CATALOG, IT_NEW, IT_OLD

    q = question.lower()  # every catalog entry, so "the 1961 Act" still picks its period after its text was removed
    regimes = {d.regime for d in CATALOG if any(a in q for a in d.aliases)} & {IT_OLD, IT_NEW}
    return regimes.pop() if len(regimes) == 1 else None


def named_laws(question: str) -> list:
    """Laws the question names, e.g. "under the Code on Wages" (from the law catalog's aliases)."""
    from app.laws.catalog import CATALOG

    q = question.lower()
    return [d for d in CATALOG if d.include and any(a in q for a in d.aliases)]


NAMED_ISSUANCE = re.compile(r"\b(?:notification|circular|order|instruction)s?\s*(?:no\.?\s*)?(\d{1,3}\s*/\s*\d{4})", re.I)


CONDITION = re.compile(r"\bwhen\s+(can|may|could|is it (allowed|possible))\b", re.I)  # a condition, not a date


def names_whole(question: str, reg, rows: list[dict] | None) -> bool:
    """The question names every word of the obligation ("advance tax", "annual general meeting"): at least two."""
    from app.facts.matcher import content_words, name_words

    row = next((r for r in rows or [] if r["id"] == reg.row_id), None)
    names = name_words(row) if row else set()
    return len(names) >= 2 and names <= content_words(question)


def register_is_enough(question: str, reg, rows: list[dict] | None = None) -> bool:
    asks_deadline = DEADLINE_WORDS.search(CONDITION.sub("", question))
    if not (reg.matched and asks_deadline and (reg.form_hit or reg.score >= STRONG_SCORE or names_whole(question, reg, rows))):
        return False
    issued = [re.sub(r"\s", "", n) for n in NAMED_ISSUANCE.findall(question)]
    if issued and rows is not None:  # "under Notification 19/2021": only a row that cites it is enough
        row = next((r for r in rows if r["id"] == reg.row_id), {})
        text = re.sub(r"\s", "", " ".join(str(v or "") for v in row.values()))
        if not any(n in text for n in issued):
            return False
    laws = named_laws(question)
    if laws and rows is not None:  # "under the Code on Wages ..." must not be answered from an EPF register row
        row = next((r for r in rows if r["id"] == reg.row_id), {})
        text = " ".join(str(row.get(k) or "") for k in ("act", "compliance", "law_section", "form")).lower()
        return any(a in text for d in laws for a in d.aliases)
    return True


def ask(question: str, rows: list[dict], rag_answer=None, web=None, on_web_answer=None) -> Reply:
    """One checked answer. rag_answer(question) -> RagAnswer replaces retrieve+write+check (tests)."""
    rag_stream = (lambda q: iter([{"type": "checked", "answer": rag_answer(q)}])) if rag_answer else None
    final = None
    for event in ask_stream(question, rows, rag_stream=rag_stream, web=web, on_web_answer=on_web_answer):
        if event and event.get("type") == "final":
            final = event
    sources = final.get("sources") or []
    text = final["answer"]
    if final["source"] in ("documents", "web"):
        text = rag.render(RagAnswer(True, text, sources))
        if final["source"] == "web":
            text = text.replace("Draft dataset", (final.get("note") or WEB_LABEL) + " Draft")
    text = "\n".join(final.get("notes") or []) + ("\n" if final.get("notes") else "") + text
    detail = {k: v for k, v in final.items() if k not in ("type", "source", "answer", "sources", "notes", "note")}
    if final["source"] in ("documents", "web"):
        detail["sources"] = sources
    if final.get("reason"):
        detail["rag_reason"] = detail.pop("reason")
    return Reply(final["source"], text, [s.get("link") for s in sources if s.get("link")], detail)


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


def ask_stream(question: str, rows: list[dict], rag_stream=None, web=None, on_web_answer=None):
    """Events for the chat page (status, draft, draft_reset, then one final), from the LangGraph flow.
    Only the final event is a checked answer. Its source is register, documents, web, clarify or none.
    A message with two or three questions is answered part by part, in one final event (S7-2)."""
    from app import split

    parts = split.split_question(question, rows)
    if len(parts) < 2:
        yield from _ask_one(question, rows, rag_stream, web, on_web_answer)
        return
    asked, extra = parts[:split.MAX_PARTS], max(0, len(parts) - split.MAX_PARTS)
    finals = []
    for i, part in enumerate(asked, 1):
        yield {"type": "draft_reset"}
        yield {"type": "status", "text": f"Question {i} of {len(asked)}: {part}"}
        final = None
        for event in _ask_one(part, rows, rag_stream, web, on_web_answer):
            if event.get("type") == "final":
                final = event
            elif event.get("type") == "status":
                yield {**event, "text": f"Question {i} of {len(asked)}: {event['text']}"}
            else:
                yield event
        finals.append(final or _final("none", "No answer.", []))
    yield {"type": "draft_reset"}
    yield split.combine(asked, finals, extra)


def _ask_one(question: str, rows: list[dict], rag_stream=None, web=None, on_web_answer=None):
    from app import flow

    from app import speed

    use_cache = rag_stream is None and web is None  # tests and callers with their own sources skip it
    if use_cache and (saved := speed.cached(question)):
        yield {"type": "status", "text": "Asked before today: showing the checked answer"}
        yield {**saved, "cached": True}
        return
    deps = {"rag_stream": rag_stream, "web": web or (web_stream if live_search_enabled() else None),
            "on_web_answer": on_web_answer}
    for event in flow.run(question, rows, deps):
        if use_cache and event and event.get("type") == "final":
            speed.remember(question, event)
        yield event
