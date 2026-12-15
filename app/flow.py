"""S5-1: the answer flow as a fixed LangGraph graph.

    clarify -> register -> retrieve -> write -> check -> (live web) -> fallback
       |          |                              |            |
      ask        exact                     checked answer   official
     first      answer                      or a quote     site answer

- clarify   (S5-3) asks for the period or the State when the answer depends on it and the question does not say.
- register  answers due dates and penalties of known forms instantly from the register.
- retrieve  knowledge files + saved official pages + Acts/Rules, reranked; limited to the period's Income-tax Act (S5-2).
- write     Llama writes a cited answer; its words stream to the page as an unchecked draft.
- check     grounding check (numbers and citations); if it fails, quote the best source sentence (S5-4).
- live_web  Brave search of the official sites, only when a key is set.
- fallback  a close register entry, or "not found".

Nodes talk to the page through LangGraph's custom stream: every event a node writes is passed on as it happens.
Helpers live in app.pipeline (and are looked up there at run time, so tests can replace them).
"""
from typing import Any, Callable, TypedDict

from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph

from app import pipeline
from app.facts.answer import answer_question
from app.rag import answer as rag
from app import gst_forms, min_wages
from app.not_found import not_found_reply
from app.rag.answer import NOT_FOUND_TEXT, RagAnswer
from app.regime import Period, detect_period, is_income_tax, period_question, state_question, state_rates_missing, missing_wage_state, STATE_RATES


class State(TypedDict, total=False):
    question: str
    rows: list
    deps: dict             # rag_stream (replaces retrieve+write+check, for tests), web, on_web_answer
    period: Period | None
    reg: Any
    hits: list | None
    reply: str | None
    doc: RagAnswer | None
    quoted: bool
    final: dict


def _final(source: str, text: str, sources: list, **extra) -> dict:
    return {"type": "final", "source": source, "answer": text, "sources": sources, **extra}


def _notes(state: State, *more: str) -> list[str]:
    p = state.get("period")
    out = [f"For {p.label}: the {p.act} apply."] if p and is_income_tax(state["question"]) else []
    return out + [m for m in more if m]


# --- nodes -------------------------------------------------------------------------------------------------

def clarify(state: State) -> State:
    q = state["question"]
    ask = state_question(q) or period_question(q)
    if ask:
        return {"final": _final("clarify", ask["text"], [], options=ask["options"], free_text=ask.get("free_text", False))}
    unknown = gst_forms.unknown_form_answer(q)  # "GSTR-12" etc. do not exist
    if unknown:
        return {"final": _final("documents", unknown, [gst_forms.SOURCE], reason="No GST return by that name")}
    if state_rates_missing(q):  # no State rates: show the Central sphere rates, labelled as Central, for reference
        state = missing_wage_state(q)
        return {"final": _final("documents", min_wages.central_fallback(q, state), [min_wages.SOURCE],
                                reason="State minimum wage rates not in the sources; Central sphere rates shown")}
    wage = min_wages.answer(q)  # Central sphere rates: exact figures from the order's table
    if wage:
        return {"final": _final("documents", wage, [min_wages.SOURCE], reason="Central sphere minimum wage table")}
    wage = min_wages.gujarat_answer(q) if STATE_RATES.search(q) or not state_question(q) else None
    if wage:
        return {"final": _final("documents", wage, min_wages.GJ_SOURCES, reason="Gujarat minimum wage circulars")}
    hit = min_wages.state_answer(q)  # other States' own notifications
    if hit:
        return {"final": _final("documents", hit[0], hit[1], reason="State minimum wage notification")}
    return {"period": detect_period(q)}


def register(state: State) -> State:
    write = get_stream_writer()
    write({"type": "status", "text": "Checking the compliance register"})
    q, rows = state["question"], state["rows"]
    p = state.get("period")
    regime = p.regime if p else pipeline.named_regime(q)
    reg = answer_question(q, rows, regime=regime) if rows else None
    if reg and pipeline.register_is_enough(q, reg, rows):
        p = state.get("period")
        text = (f"For {p.label}: the {p.act} apply.\n" if p and reg_is_income_tax(reg, rows) else "") + reg.text
        return {"reg": reg, "final": _final("register", text, pipeline._register_sources(reg, rows), row_id=reg.row_id)}
    return {"reg": reg}


def reg_is_income_tax(reg, rows) -> bool:
    row = next((r for r in rows if r["id"] == reg.row_id), {})
    return "income tax" in str(row.get("area", "")).lower() or "tds" in str(row.get("area", "")).lower()


def retrieve(state: State) -> State:
    get_stream_writer()({"type": "status", "text": "Searching the documents, official pages and laws (about a minute on this laptop)"})
    p = state.get("period")
    return {"hits": pipeline.document_hits(state["question"], regime=p.regime if p else None)}


def write_answer(state: State) -> State:
    write = get_stream_writer()
    q, hits = state["question"], state.get("hits")
    custom = state["deps"].get("rag_stream")
    if custom:  # one function does retrieve+write+check (tests, or a caller with its own documents)
        doc = None
        for event in custom(q):
            if event["type"] == "draft":
                write(event)
            else:
                doc = event["answer"]
        return {"doc": doc}
    if not rag.passes_gate(hits or []):
        return {"doc": RagAnswer(False, NOT_FOUND_TEXT, reason="no similar passage")}
    p = state.get("period")
    parts = []
    for piece in pipeline.llm_stream(rag.SYSTEM, rag.build_prompt(q, hits, p.note() if p else None)):
        parts.append(piece)
        write({"type": "draft", "text": piece})
    return {"reply": "".join(parts).strip()}


def check(state: State) -> State:
    doc = state.get("doc")
    if doc is None:
        doc = rag.finish(state.get("reply") or "", state["hits"], state["question"])
    if not doc.found and state.get("hits"):
        from app.rag.quote import quote_answer

        quoted = None
        if doc.reason.startswith("failed grounding"):
            quoted = quote_answer(state["question"], state["hits"])
        elif doc.reason.startswith("model said"):  # only a sentence naming the exact section or form asked about
            quoted = quote_answer(state["question"], state["hits"], need_code=True)
        if quoted:
            return {"doc": quoted, "quoted": True}
    return {"doc": doc, "quoted": False}


def answered(state: State) -> State:
    from app.rag.quote import QUOTED_NOTE

    q, doc = state["question"], state["doc"]
    extra = {"reason": doc.reason} if state.get("quoted") else {}
    quoted_note = ("The model did not write an answer, so the exact words of the source that names this section are shown."
                   if "names the section" in doc.reason else QUOTED_NOTE)
    notes = _notes(state, quoted_note if state.get("quoted") else "")
    label = pipeline.web_label(doc.sources)
    if label:
        if label == pipeline.WEB_LABEL and state["deps"].get("on_web_answer"):  # approved pages need no second review
            state["deps"]["on_web_answer"](q, doc)
        return {"final": _final("web", doc.text, doc.sources, note=label, notes=notes, **extra)}
    return {"final": _final("documents", doc.text, doc.sources, notes=notes, **extra)}


def live_web(state: State) -> State:
    write = get_stream_writer()
    write({"type": "status", "text": "Not in the documents; searching official government websites live"})
    write({"type": "draft_reset"})
    live = None
    for event in state["deps"]["web"](state["question"]):
        if event["type"] == "draft":
            write(event)
        else:
            live = event["answer"]
    if live and live.found:
        if state["deps"].get("on_web_answer"):
            state["deps"]["on_web_answer"](state["question"], live)
        return {"final": _final("web", live.text, live.sources, note=pipeline.WEB_LABEL, notes=_notes(state))}
    return {}


def fallback(state: State) -> State:
    reg, rows, doc = state.get("reg"), state["rows"], state["doc"]
    if pipeline.register_is_close(reg, state["question"], rows):
        return {"final": _final("register", "Not in the knowledge files; closest register entry:\n" + reg.text,
                                pipeline._register_sources(reg, rows), row_id=reg.row_id, reason=doc.reason)}
    return {"final": _final("none", not_found_reply(state["question"]), [], reason=doc.reason)}


# --- edges -------------------------------------------------------------------------------------------------

def _done_or(next_node: str) -> Callable[[State], str]:
    return lambda s: END if s.get("final") else next_node


def _after_check(state: State) -> str:
    if state["doc"].found:
        return "answered"
    return "live_web" if state["deps"].get("web") else "fallback"


def build():
    g = StateGraph(State)
    for name, fn in [("clarify", clarify), ("register", register), ("retrieve", retrieve), ("write", write_answer),
                     ("check", check), ("answered", answered), ("live_web", live_web), ("fallback", fallback)]:
        g.add_node(name, fn)
    g.add_edge(START, "clarify")
    g.add_conditional_edges("clarify", _done_or("register"), ["register", END])
    g.add_conditional_edges("register", lambda s: END if s.get("final") else
                            ("write" if s["deps"].get("rag_stream") else "retrieve"), ["retrieve", "write", END])
    g.add_edge("retrieve", "write")
    g.add_edge("write", "check")
    g.add_conditional_edges("check", _after_check, ["answered", "live_web", "fallback"])
    g.add_edge("answered", END)
    g.add_conditional_edges("live_web", _done_or("fallback"), ["fallback", END])
    g.add_edge("fallback", END)
    return g.compile()


GRAPH = build()


def run(question: str, rows: list[dict], deps: dict):
    """Events for the chat page: status, draft, draft_reset ... then exactly one final event.
    The final event carries "timings": seconds spent in each step (retrieve, quote, write, check, ...)."""
    import time

    final, timings, last = None, {}, time.perf_counter()
    for mode, data in GRAPH.stream({"question": question, "rows": rows, "deps": deps},
                                   stream_mode=["custom", "updates"]):
        if mode == "custom":
            yield data
            continue
        now = time.perf_counter()
        for node, update in data.items():
            timings[node] = round(timings.get(node, 0) + now - last, 2)
            if update and update.get("final"):
                final = update["final"]
        last = now
    if final is not None:
        final = {**final, "timings": timings}
    yield final
