"""Find the register row(s) a question is about, with no LLM.

Scoring: a form code in the question (GSTR-3B, AOC-4, 24Q, Form 16) counts most;
then shared words with the compliance name, the area, and monthly/quarterly hints.
Rules whose validity has ended rank lower, so the current rule wins over the old regime.
"""
import re
from dataclasses import dataclass
from datetime import date

FORM_CODE = re.compile(r"[A-Za-z]{2,6}[- ]?\d+[A-Za-z]{0,3}\b|\b\d+[A-Za-z]{1,3}\b")
WORD_FORMS = {"iff", "ecr", "itr", "tan", "xbrl"}
# Labour-code forms use roman numerals: "Form XIX", "Form XIII / XIV". Two letters or more, so "Form I" (MSME Form I) stays apart.
ROMAN_FORM = re.compile(r"(?:\bform\s+|/\s*)([ivxl]{2,6})\b", re.I)
STOP = {
    "a", "an", "the", "of", "for", "to", "in", "on", "and", "or", "is", "are", "what", "when", "which",
    "who", "how", "do", "does", "i", "we", "my", "our", "it", "be", "by", "with", "under", "about",
    "date", "dates", "due", "last", "deadline", "file", "filing", "pay", "need", "required", "rule",
    "rules", "tell", "me", "please", "can", "should", "will", "there", "any", "this", "that", "per",
    "from", "rs", "form", "return", "returns", "not", "no", "done", "get", "getting",
}
ALIASES = {"agm": "annual general meeting", "egm": "extraordinary general meeting",
           "brokerage": "commission"}  # TDS: commission and brokerage share s.194H
AREA_WORDS = {
    "GST": {"gst", "cgst", "igst", "sgst", "gstn"},
    "TDS / Income tax": {"tds", "tcs", "income", "deductor", "deduction", "salary"},
    "Companies Act / ROC": {"roc", "mca", "company", "companies", "director", "directors", "board", "agm"},
    "EPF, ESI and labour": {"epf", "pf", "esi", "esic", "labour", "provident", "wages", "wage", "gratuity", "employee", "employees"},
}
WHOLE_NAME_WEIGHT = 2
FORM_WEIGHT, AREA_WEIGHT, FREQ_WEIGHT, DUE_WEIGHT, EXPIRED_PENALTY, MIN_SCORE = 10, 2, 2, 1, 3, 2
DUE_WORDS = {"due", "deadline", "last", "when", "by"}
PENALTY_WORDS = {"late", "fee", "fees", "penalty", "penalties", "fine", "interest"}
MAX_PENALTY_HITS = 4
OTHER_ACT = -100  # a row for the other Income-tax Act than the period asked about never wins
NO_DUE = ("not in dataset", "not in knowledge files")


def _compact(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


SYNONYMS = {"maximum": "max", "minimum": "min", "fees": "fee", "deposited": "deposit", "deducted": "deduct",
            "daily": "day", "days": "day", "paying": "pay", "paid": "pay", "payment": "pay", "payments": "pay"}
SECTION = re.compile(r"\b(?:section|sec\.?|s\.|u/s)\s*(\d{2,3}(?:[-\s]?[A-Z]{1,3})?)\b", re.I)
SECTION_WEIGHT = 5


def _stem(word: str) -> str:
    word = SYNONYMS.get(word, word)
    if len(word) > 6 and word.endswith("ed"):  # "deposited" ~ "deposit"
        word = word[:-2]
    return word[:-1] if len(word) > 3 and word.endswith("s") else word


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def form_keys(form: str | None) -> set[str]:
    if not form:
        return set()
    keys = {_compact(m) for m in FORM_CODE.findall(form)}
    keys |= {w for w in _words(form) if w in WORD_FORMS}
    keys |= {"form" + m.lower() for m in ROMAN_FORM.findall(form)}
    return {k for k in keys if len(k) >= 3}


def question_grams(question: str) -> set[str]:
    words = _words(question)
    # "MSME Form 1" / "MSME Form I" = MSME-1: also join the code without the word "form" (roman "i" = 1)
    plain = [("1" if w == "i" and i and words[i - 1] == "form" else w) for i, w in enumerate(words)]
    plain = [w for w in plain if w != "form"]
    grams = set(words) | {"".join(plain[i:i + 2]) for i in range(len(plain) - 1)}
    for n in (2, 3):
        grams |= {"".join(words[i:i + n]) for i in range(len(words) - n + 1)}
    return grams


TDS_RETURN = re.compile(r"\b(tds|tcs)\s+returns?\b", re.I)  # people say "TDS return" for the quarterly TDS statement


def content_words(text: str | None) -> set[str]:
    text = TDS_RETURN.sub(r"\1 statement", text or "")
    words = [x for w in _words(text) for x in _words(ALIASES.get(w, w))]  # "AGM" = annual general meeting
    return {_stem(w) for w in words if w not in STOP and not w.isdigit()}


def name_words(row: dict) -> set[str]:
    """Words of the obligation's name, without those that only repeat the form code. Only the code is removed:
    "LLP" in "Form 11 (LLP)" still names the obligation, or "LLP annual return" would tie with GSTR-9."""
    codes = " ".join(FORM_CODE.findall(row.get("form") or ""))
    return content_words(row.get("compliance")) - content_words(codes) - {_stem(w) for w in _words(codes)}


@dataclass
class Match:
    row: dict
    score: float
    form_hit: bool
    name_hits: int = 0  # question words shared with the obligation's name


def is_expired(row: dict, today: date) -> bool:
    end = row.get("valid_until_date")
    return bool(end and end < today)


def row_regimes(row: dict) -> set[str]:
    """Which Income-tax Act a register row belongs to, from its "act" column ("IT Act 1961 / IT Act 2025" = both)."""
    from app.laws.catalog import IT_NEW, IT_OLD

    act = (row.get("act") or "").lower()
    old, new = re.search(r"\bact,?\s*1961\b", act), re.search(r"\bact,?\s*2025\b", act)  # not "FY 2025-26"
    return ({IT_OLD} if old else set()) | ({IT_NEW} if new else set())


def score_row(question: str, row: dict, today: date, regime: str | None = None) -> Match:
    grams = question_grams(question)
    q_words = content_words(question)
    form_hit = bool(form_keys(row.get("form")) & grams)
    score = FORM_WEIGHT if form_hit else 0
    # Words that only repeat the form code (e.g. "GSTR-3B" in a compliance name) are already counted.
    names = name_words(row)
    asks_penalty = bool(set(_words(question)) & PENALTY_WORDS)
    if asks_penalty:  # "late fee" is scored once, from the penalty column below, not again from the row's name
        names -= {_stem(w) for w in PENALTY_WORDS}
    name_hits = len(q_words & names)
    score += name_hits
    if names and names <= q_words:  # the question names the whole obligation ("return of deposits")
        score += WHOLE_NAME_WEIGHT
    due = (row.get("due_rule") or "").lower()
    if set(_words(question)) & DUE_WORDS and due and not due.startswith(NO_DUE):
        score += DUE_WEIGHT
    if q_words & AREA_WORDS.get(row.get("area") or "", set()):
        score += AREA_WEIGHT
    freq = (row.get("frequency") or "").lower()
    if q_words & {"quarter", "quarterly", "qrmp"} and "quarter" in freq:
        score += FREQ_WEIGHT
    if q_words & {"month", "monthly"} and "month" in freq:
        score += FREQ_WEIGHT
    sections = {_compact(m) for m in SECTION.findall(question)}
    if sections:  # "under section 194-IA" finds the row whose section column lists s.194-IA
        where = _compact(" ".join(str(row.get(k) or "") for k in ("law_section", "applicability", "compliance")))
        if any(sec in where for sec in sections):
            score += SECTION_WEIGHT
    penalty = (row.get("penalty") or "").lower()
    if asks_penalty and penalty and not penalty.startswith(NO_DUE):
        # "maximum late fee for a nil return" should find the row whose penalty column says "max ... nil Rs 500"
        specific = (q_words & content_words(penalty)) - {_stem(w) for w in PENALTY_WORDS} - content_words(row.get("form"))
        specific -= {w for w in specific if any(c.isdigit() for c in w)}  # "3b" of GSTR-3B is the form, not a detail
        specific -= names  # a word already counted from the obligation's name does not count again
        score += 1 + min(len(specific), MAX_PENALTY_HITS)
    regimes = row_regimes(row)
    if regime and regimes and regime not in regimes:
        score += OTHER_ACT
    elif is_expired(row, today) and not (regime and regime in regimes):  # an old rule is right for an old period
        score -= EXPIRED_PENALTY
    return Match(row, score, form_hit, name_hits)


def find_matches(question: str, rows: list[dict], today: date | None = None, limit: int = 4,
                 regime: str | None = None) -> list[Match]:
    """Best matches first; empty when nothing clears the minimum score. With a regime (the Income-tax Act of the
    period asked about), rows of the other Act are left out."""
    today = today or date.today()
    scored = [score_row(question, r, today, regime) for r in rows]
    scored = [m for m in scored if m.score >= MIN_SCORE]
    scored.sort(key=lambda m: (-m.score, -m.name_hits, m.row["id"]))  # on a tie, the row whose name fits best
    if not scored:
        return []
    best = scored[0]
    # Keep close runners-up so the answer can point to related rows (e.g. the QRMP or old-regime version).
    return [best] + [m for m in scored[1:] if m.score >= best.score - 4][: limit - 1]
