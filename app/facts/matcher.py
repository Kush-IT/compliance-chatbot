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
STOP = {
    "a", "an", "the", "of", "for", "to", "in", "on", "and", "or", "is", "are", "what", "when", "which",
    "who", "how", "do", "does", "i", "we", "my", "our", "it", "be", "by", "with", "under", "about",
    "date", "dates", "due", "last", "deadline", "file", "filing", "pay", "need", "required", "rule",
    "rules", "tell", "me", "please", "can", "should", "will", "there", "any", "this", "that", "per",
    "from", "rs", "form", "return", "returns",
}
AREA_WORDS = {
    "GST": {"gst", "cgst", "igst", "sgst", "gstn"},
    "TDS / Income tax": {"tds", "tcs", "income", "deductor", "deduction", "salary"},
    "Companies Act / ROC": {"roc", "mca", "company", "companies", "director", "directors", "board", "agm"},
    "EPF, ESI and labour": {"epf", "pf", "esi", "esic", "labour", "provident", "wages", "wage", "gratuity", "employee", "employees"},
}
FORM_WEIGHT, AREA_WEIGHT, FREQ_WEIGHT, DUE_WEIGHT, EXPIRED_PENALTY, MIN_SCORE = 10, 2, 2, 1, 3, 2
DUE_WORDS = {"due", "deadline", "last", "when", "by"}
NO_DUE = ("not in dataset", "not in knowledge files")


def _compact(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _stem(word: str) -> str:
    return word[:-1] if len(word) > 3 and word.endswith("s") else word


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def form_keys(form: str | None) -> set[str]:
    if not form:
        return set()
    keys = {_compact(m) for m in FORM_CODE.findall(form)}
    keys |= {w for w in _words(form) if w in WORD_FORMS}
    return {k for k in keys if len(k) >= 3}


def question_grams(question: str) -> set[str]:
    words = _words(question)
    grams = set(words)
    for n in (2, 3):
        grams |= {"".join(words[i:i + n]) for i in range(len(words) - n + 1)}
    return grams


def content_words(text: str | None) -> set[str]:
    return {_stem(w) for w in _words(text or "") if w not in STOP and not w.isdigit()}


@dataclass
class Match:
    row: dict
    score: float
    form_hit: bool
    name_hits: int = 0  # question words shared with the obligation's name


def is_expired(row: dict, today: date) -> bool:
    end = row.get("valid_until_date")
    return bool(end and end < today)


def score_row(question: str, row: dict, today: date) -> Match:
    grams = question_grams(question)
    q_words = content_words(question)
    form_hit = bool(form_keys(row.get("form")) & grams)
    score = FORM_WEIGHT if form_hit else 0
    # Words that only repeat the form code (e.g. "GSTR-3B" in a compliance name) are already counted.
    name_words = content_words(row.get("compliance")) - content_words(row.get("form"))
    name_hits = len(q_words & name_words)
    score += name_hits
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
    if is_expired(row, today):
        score -= EXPIRED_PENALTY
    return Match(row, score, form_hit, name_hits)


def find_matches(question: str, rows: list[dict], today: date | None = None, limit: int = 4) -> list[Match]:
    """Best matches first; empty when nothing clears the minimum score."""
    today = today or date.today()
    scored = [score_row(question, r, today) for r in rows]
    scored = [m for m in scored if m.score >= MIN_SCORE]
    scored.sort(key=lambda m: (-m.score, m.row["id"]))
    if not scored:
        return []
    best = scored[0]
    # Keep close runners-up so the answer can point to related rows (e.g. the QRMP or old-regime version).
    return [best] + [m for m in scored[1:] if m.score >= best.score - 4][: limit - 1]
