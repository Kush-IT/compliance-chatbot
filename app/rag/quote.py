"""S5-4: template fallback. When the model's answer fails the grounding check, quote the one sentence of the
sources that best answers the question, word for word, with its citation. Nothing is paraphrased, so no number
can be changed. Used only for grounding failures, never when the model said the sources do not answer."""
import re

from app.rag import rerank
from app.rag.answer import RagAnswer, _words, source_list
from app.rag.retrieve import Hit

MIN_SCORE = 0.5   # cross-encoder relevance of the quoted sentence
MIN_SHARED = 2    # topic words the sentence must share with the question: the reranker alone scores junk high
MONTHS = re.compile(r"^(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)")
MIN_CHARS, MAX_CHARS = 40, 450
SPLIT = re.compile(r"(?<=[.;:])\s+(?=[A-Z(])")
QUOTED_NOTE = "The written answer did not pass the number check, so the exact words of the source are shown."


def candidate_sentences(hits: list[Hit]) -> list[tuple[int, str]]:
    from app.rag.answer import NON_ANSWER

    out = []
    for n, h in enumerate(hits, 1):
        # Drop the title line. A bullet ("- ...") starts a new piece; other line breaks are PDF wrapping.
        body = re.sub(r"\n\s*-\s+", "\n\u2022 ", "\n".join(h.chunk.text.splitlines()[1:]))
        for piece in body.split("\n\u2022 "):
            for sent in SPLIT.split(re.sub(r"\s+", " ", piece)):
                sent = sent.strip(" -\u2022")
                if MIN_CHARS <= len(sent) <= MAX_CHARS and not NON_ANSWER.search(sent):
                    out.append((n, sent))
    return out


def topic_words(text: str) -> set[str]:
    """Content words without months (a date alone does not make a sentence relevant), plural 's' dropped."""
    return {w.rstrip("s") for w in _words(text) if not MONTHS.match(w)}


CODE = re.compile(r"\b(?:section|sec\.?|s\.|u/s|rule|form)\s*(\d{1,3}[A-Z]{0,3}(?:-[A-Z]{1,3})?)\b"
                  r"|\b([A-Z]{2,6}-?\d{1,2}[A-Z]?)\b", re.I)


def named_codes(question: str) -> set[str]:
    """Sections and form codes the question names: "section 271H" -> {"271h"}, "GSTR-9C" -> {"gstr9c"}."""
    return {re.sub(r"[^a-z0-9]", "", (a or b).lower()) for a, b in CODE.findall(question)}


def _has_code(sentence: str, codes: set[str]) -> bool:
    found = {re.sub(r"[^a-z0-9]", "", (a or b).lower()) for a, b in CODE.findall(sentence)}
    return bool(found & codes)


def best_sentence(question: str, hits: list[Hit], score_fn=None, need_code: bool = False,
                  min_shared: int = MIN_SHARED) -> tuple[int, str, float] | None:
    """The source sentence that best answers the question: (passage number, sentence, reranker score)."""
    asked = topic_words(question)
    cands = [(n, s) for n, s in candidate_sentences(hits) if len(asked & topic_words(s)) >= min_shared]
    if need_code:
        codes = named_codes(question)
        cands = [(n, s) for n, s in cands if codes and _has_code(s, codes)]
    if not cands:
        return None
    scores = (score_fn or rerank.scores)(question, [s for _, s in cands])
    (n, sent), best = max(zip(cands, scores), key=lambda x: x[1])
    return n, sent, float(best)


def quote_answer(question: str, hits: list[Hit], score_fn=None, need_code: bool = False) -> RagAnswer | None:
    """need_code: only quote a sentence that names the same section or form as the question (used when the model
    said "not found" although a passage is about exactly what was asked)."""
    found = best_sentence(question, hits, score_fn, need_code)
    if not found or found[2] < MIN_SCORE:
        return None
    n, sent, _ = found
    text = f'The source says: "{sent}" [{n}]'
    why = "quoted: the model found no answer, but this source names the section asked about" if need_code \
        else "quoted: the written answer failed the number check"
    return RagAnswer(True, text, source_list(hits, {n}), reason=why,
                     passages=[{"n": n, "link": hits[n - 1].chunk.meta.get("link"), "text": hits[n - 1].chunk.text}])
