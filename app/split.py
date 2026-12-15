"""Split a question that asks about two or three things into separate questions (S7-2).

"When is GSTR-1 due and when is GSTR-3B due?"      -> two questions (each half is a full question)
"When are AOC-4 and MGT-7 due?"                     -> "When are AOC-4 due?", "When are MGT-7 due?"
"What is the TDS rate on rent and on professional fees?" -> the second half borrows "What is the TDS rate"
"When is GSTR-1 due? What about GSTR-3B?"           -> the second question borrows the first one's wording

A question stays whole when its halves cannot stand alone ("due date and late fee of GSTR-3B": one register row
answers both), when it compares things ("difference between GSTR-2A and GSTR-2B"), or when both halves would be
answered by the same register row.
"""
import re

MAX_PARTS = 3

# Form codes: GSTR-3B, AOC-4, MGT-7, 24Q, 26AS, 194C, Form 15CA. Not ordinals or amounts (30th, 5L, 10am).
FORM = re.compile(r"\b(?:[A-Za-z]{2,6}[- ]?\d+[A-Za-z]{0,3}|\d{2,3}[A-Za-z]{1,4}|\d{3}-[A-Za-z]{1,2})\b")
NOT_FORM = re.compile(r"^\d+(st|nd|rd|th|am|pm|l|cr|k|km|lakh|crore|days?|hrs?)$|^(fy|ay|ty|rs|inr|no)[- ]?\d", re.I)
LIST_SEP = r"\s*(?:,|/|&|\band\b|\bas well as\b)\s*"
COMPARE = re.compile(r"\b(between|difference|differ|compare|comparison|vs\.?|versus|both|together|which (one|is) first|"
                     r"first|before|after|instead|same as|relation|linked|reconcil\w*|match\w*)\b", re.I)
SENTENCE_END = re.compile(r"(?<=\?)\s+|\s*;\s*|\s*\n+\s*")
JOINER = re.compile(r"\s*,?\s+(?:and also|and|also|as well as|plus|&)\s+", re.I)
QWORD = re.compile(r"^(?:also\s+)?(what|when|how|which|who|whom|why|where|is|are|does|do|did|can|could|should|"
                   r"will|would|may|must|by when|till when|until when|tell me|give me|kya|kab|kitna|kitne)\b", re.I)
PREPS = ("on", "for", "of", "under", "in", "to", "from", "about", "with")
# Words that do not name a topic by themselves: "what is its late fee" needs the half before it.
GENERIC = {"late", "fee", "penalty", "penalties", "interest", "due", "date", "deadline", "rate", "rates", "threshold",
           "limit", "time", "last", "it", "its", "this", "that", "these", "those", "they", "them", "same", "also",
           "about", "much", "many", "day", "month", "year", "what", "else", "other", "applicable", "apply"}


def forms(text: str) -> list[str]:
    return [m.group(0) for m in FORM.finditer(text) if not NOT_FORM.match(m.group(0))]


def _topic_words(text: str) -> set[str]:
    from app.facts.matcher import content_words

    return {w for w in content_words(text) if w not in GENERIC and not w.isdigit()}


def _beyond_forms(text: str) -> set[str]:
    """Topic words other than the form codes themselves ("what about GSTR-3B" has none)."""
    return _topic_words(text) - _topic_words(" ".join(forms(text)))


def _strong_row(question: str, rows: list[dict]) -> int | None:
    """The register row that clearly answers this part, if any."""
    from app.facts.answer import answer_question

    a = answer_question(question, rows) if rows else None
    if a and a.matched and (getattr(a, "form_hit", False) or a.score >= 4):
        return a.row_id
    return None


def _expand_form_list(question: str) -> list[str]:
    """"When are AOC-4 and MGT-7 due?" -> one question per form, the rest of the wording kept."""
    codes = forms(question)
    if len(codes) < 2:
        return [question]
    code = r"(?:" + "|".join(re.escape(c) for c in sorted(set(codes), key=len, reverse=True)) + r")"
    m = re.search(rf"{code}(?:{LIST_SEP}(?:form\s+)?{code})+", question, re.I)
    if not m:
        return [question]
    listed = forms(m.group(0))
    if len(listed) < 2:
        return [question]
    return [question[:m.start()] + c + question[m.end():] for c in dict.fromkeys(listed)]


def _resolve(left: str, right: str) -> str | None:
    """Make the second half a full question, borrowing words from the first half. None if it cannot."""
    right = re.sub(r"^(also|then)\s+", "", right.strip(" ?.,"), flags=re.I)
    if QWORD.match(right) and _topic_words(right):
        if not _beyond_forms(right) and forms(right) and forms(left):
            # "What about GSTR-3B?" -> the first question with the form swapped
            return _swap_form(left, forms(right)[0])
        return right
    if forms(right) and not _beyond_forms(right):
        return _swap_form(left, forms(right)[0]) if forms(left) else None  # "... GSTR-1 due and GSTR-3B?"
    first = right.split(" ", 1)[0].lower()
    if first in PREPS:  # "TDS rate on rent and on professional fees"
        i = left.lower().rfind(f" {first} ")
        if i > 0:
            return left[:i] + " " + right
    return None


def _swap_form(question: str, new: str) -> str | None:
    old = forms(question)
    return question.replace(old[-1], new, 1).rstrip(" ?") + "?" if old else None


def _sentence_parts(question: str) -> list[str]:
    parts = [p.strip() for p in SENTENCE_END.split(question) if p and p.strip(" ?.")]
    out: list[str] = []
    for p in parts:
        if out and (not QWORD.match(p) or not _beyond_forms(p)):
            resolved = _resolve(out[-1], p)
            if resolved:
                out.append(resolved)
                continue
            out[-1] = out[-1].rstrip(" ?") + " " + p  # cannot stand alone: keep it with the question before
            continue
        out.append(p)
    return out


def _joined_parts(sentence: str) -> list[str]:
    pieces = JOINER.split(sentence)
    if len(pieces) < 2:
        return [sentence]
    out = [pieces[0]]
    for piece in pieces[1:]:
        resolved = _resolve(out[-1], piece)
        if resolved and len(_topic_words(out[-1])) >= 1:
            out.append(resolved)
        else:
            out[-1] = f"{out[-1]} and {piece}"
    return out


def split_question(question: str, rows: list[dict] | None = None) -> list[str]:
    """The separate questions in one message, or [question] when it is one question."""
    q = question.strip()
    if COMPARE.search(q):
        return [q]
    parts: list[str] = []
    for sentence in _sentence_parts(q):
        listed = _expand_form_list(sentence)  # "GSTR-1 and GSTR-3B due dates": one question per form
        if len(listed) > 1:
            parts += listed
            continue
        for piece in _joined_parts(sentence):
            parts += _expand_form_list(piece)
    parts = [p.strip(" ,.") + ("" if p.strip().endswith("?") else "?") for p in parts if _topic_words(p)]
    parts = list(dict.fromkeys(parts))
    if len(parts) < 2:
        return [q]
    if rows is not None:  # two halves answered by the same register row: the row already answers both
        seen: dict[int, int] = {}
        kept: list[str] = []
        for p in parts:
            row = _strong_row(p, rows)
            if row is not None and row in seen:
                continue
            if row is not None:
                seen[row] = len(kept)
            kept.append(p)
        if len(kept) < 2:
            return [q]
        parts = kept
    return parts  # the caller answers the first MAX_PARTS


# --- answers ------------------------------------------------------------------------------------------------

CITE = re.compile(r"\[(\d+)\]")
SOURCE_ORDER = ("web", "documents", "register", "clarify", "none")


def combine(parts: list[str], finals: list[dict], extra_parts: int = 0) -> dict:
    """One final event: each part's answer under its question, sources renumbered [1], [2] ... across parts."""
    blocks, sources, notes = [], [], []
    for i, (part, f) in enumerate(zip(parts, finals), 1):
        offset = len(sources)
        own = {s.get("n") for s in f.get("sources") or []}
        text = CITE.sub(lambda m: f"[{int(m.group(1)) + offset}]" if int(m.group(1)) in own else m.group(0),
                        f.get("answer") or "")
        head = "\n".join(f.get("notes") or [])
        blocks.append(f"{i}. {part}\n" + (head + "\n" if head else "") + text.strip())
        sources += [{**s, "n": s.get("n", 0) + offset} for s in f.get("sources") or []]
        if f.get("note") and f["note"] not in notes:
            notes.append(f["note"])
    if extra_parts:
        blocks.append(f"I answered the first {len(parts)} questions; please ask the other {extra_parts} separately.")
    kinds = [f.get("source", "none") for f in finals]
    answered = [k for k in kinds if k not in ("clarify", "none")]
    source = next((k for k in SOURCE_ORDER if k in answered), None) or next(k for k in SOURCE_ORDER if k in kinds)
    final = {"type": "final", "source": source, "answer": "\n\n".join(blocks), "sources": sources,
             "parts": [{"question": p, "source": k} for p, k in zip(parts, kinds)]}
    if notes:
        final["note"] = notes[0]
    timings: dict = {}
    for f in finals:
        for step, secs in (f.get("timings") or {}).items():
            timings[step] = round(timings.get(step, 0) + secs, 2)
    if timings:
        final["timings"] = timings
    return final
