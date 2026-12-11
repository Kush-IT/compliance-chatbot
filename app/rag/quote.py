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
    out = []
    for n, h in enumerate(hits, 1):
        body = " ".join(h.chunk.text.splitlines()[1:])  # drop the title line; join PDF line breaks
        body = re.sub(r"\s+", " ", body)
        for sent in SPLIT.split(body):
            sent = sent.strip(" -")
            if MIN_CHARS <= len(sent) <= MAX_CHARS:
                out.append((n, sent))
    return out


def topic_words(text: str) -> set[str]:
    """Content words without months (a date alone does not make a sentence relevant), plural 's' dropped."""
    return {w.rstrip("s") for w in _words(text) if not MONTHS.match(w)}


def quote_answer(question: str, hits: list[Hit], score_fn=None) -> RagAnswer | None:
    asked = topic_words(question)
    cands = [(n, s) for n, s in candidate_sentences(hits) if len(asked & topic_words(s)) >= MIN_SHARED]
    if not cands:
        return None
    scores = (score_fn or rerank.scores)(question, [s for _, s in cands])
    (n, sent), best = max(zip(cands, scores), key=lambda x: x[1])
    if best < MIN_SCORE:
        return None
    text = f'The source says: "{sent}" [{n}]'
    return RagAnswer(True, text, source_list(hits, {n}), reason="quoted: the written answer failed the number check",
                     passages=[{"n": n, "link": hits[n - 1].chunk.meta.get("link"), "text": hits[n - 1].chunk.text}])
