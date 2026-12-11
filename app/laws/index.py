"""S4-3: search the Acts, Rules and notifications. BM25 over every section chunk picks 40 candidates (plus any
section the question names, e.g. "section 16"), then the cross-encoder reranks them.

  python -m app.laws.index      extract (with OCR), split by section and save data/laws/chunks.jsonl
"""
import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path

from rank_bm25 import BM25Plus

from app.config import REPO_DIR, settings
from app.laws.catalog import CATALOG, IT_NEW, IT_OLD, included
from app.laws.extract import extract
from app.laws.sections import chunks_for
from app.rag import rerank
from app.rag.chunker import Chunk
from app.rag.index import tokens
from app.rag.retrieve import Hit

STORE = REPO_DIR / "data" / "laws" / "chunks.jsonl"
SHORTLIST = 40
HEADING_SHORTLIST = 10  # sections whose heading matches the question ("what is a tax year" -> 'Definition of "tax year"')
SECTION_REF = re.compile(r"\b(?:section|sec\.?|s\.|rule|r\.|regulation|para(?:graph)?)\s*(\d{1,3}[A-Z]{0,4})\b", re.I)
STATES = ["Gujarat", "Maharashtra"]
AREA_HINTS = {
    "GST": r"\b(gst|gstr[-\s]?\w*|cgst|igst|sgst|input tax credit|itc|e-?way|e-?invoice|composition|hsn|reverse charge)\b",
    "Income tax": r"\b(income[-\s]?tax|itr|tds|tcs|tax year|assessment year|previous year|form (16|24q|26q|26as)|pan|advance tax"
                  r"|return of income|tax audit|assessee"
                  r"|section 80\w*|cbdt)\b",
    "Labour": r"\b(pf|epf|epfo|provident fund|esi|esic|wages?|gratuity|bonus|labour|employees?'? (state|provident)|ecr"
              r"|maternity|factory|industrial|retrenchment|lay-?off|strike)\b",
    "Companies": r"\b(compan(y|ies)|director|din|roc|mca|aoc-?4|mgt-?7|board meeting|agm|auditor|kmp|dir-?3)\b",
}
PINNED = 1.0  # a section the question names explicitly ("section 16 of the CGST Act") goes first


def build(log=print) -> int:
    root = Path(settings.dataset_dir)
    STORE.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with STORE.open("w", encoding="utf-8") as f:
        for doc in included():
            pages = extract(root / doc.file, log=log)["pages"]
            chunks = chunks_for(doc, hashlib.sha1(doc.file.encode()).hexdigest()[:10], pages)
            for c in chunks:
                f.write(json.dumps({"id": c.id, "text": c.text, "meta": c.meta}, ensure_ascii=False) + "\n")
            n += len(chunks)
            log(f"{len(chunks):5} chunks  {doc.title}")
    log(f"Saved {n} law chunks to {STORE}")
    return n


class LawIndex:
    def __init__(self, store: Path = STORE):
        rows = [json.loads(x) for x in store.read_text(encoding="utf-8").splitlines()] if store.exists() else []
        self.chunks = [Chunk(r["id"], r["text"], r["meta"]) for r in rows]
        self.bm25 = BM25Plus([tokens(c.text) for c in self.chunks]) if self.chunks else None
        self.heads = [i for i, c in enumerate(self.chunks) if c.meta["part"] == 0 and c.meta["heading"]]
        self.head_bm25 = BM25Plus([tokens(self.chunks[i].meta["heading"]) for i in self.heads]) if self.heads else None

    def allowed(self, question: str, regime: str | None = None) -> list[int]:
        """Central laws (plus a State's law when the question names the State), of the areas the question is about."""
        q = question.lower()
        named = {s for s in STATES if s.lower() in q}
        laws = [d for d in CATALOG if any(a in q for a in d.aliases)]
        if laws:  # the question names a law: that law's regime only (its Act and Rules), e.g. "under the 1961 Act"
            regimes = {d.regime for d in laws}
            keep = lambda c: c.meta["regime"] in regimes
        else:
            areas = {a for a, rx in AREA_HINTS.items() if re.search(rx, q)}
            keep = lambda c: not areas or c.meta["area"] in areas
        other_it = {IT_OLD, IT_NEW} - {regime} if regime else set()  # the period picks one Income-tax Act
        return [i for i, c in enumerate(self.chunks)
                if (c.meta["jurisdiction"] == "Central" or c.meta["jurisdiction"] in named) and keep(c)
                and c.meta["regime"] not in other_it]

    def named_sections(self, question: str) -> list[int]:
        """Chunks of a section the question names in a law it names: 'section 16 of the CGST Act'."""
        q = question.lower()
        refs = {m.upper() for m in SECTION_REF.findall(question)}
        docs = {d.file for d in CATALOG if any(a in q for a in d.aliases)}
        if not refs or not docs:
            return []
        return [i for i, c in enumerate(self.chunks)
                if c.meta["doc"] in docs and c.meta["section"].upper() in refs and c.meta["part"] <= 1]

    def candidates(self, question: str, n: int = SHORTLIST, regime: str | None = None) -> list[tuple[Chunk, float]]:
        allowed = self.allowed(question, regime)
        scores = self.bm25.get_scores(tokens(question))
        best = sorted(allowed, key=lambda i: -scores[i])[:n]
        if self.head_bm25:
            ok = set(allowed)
            hs = self.head_bm25.get_scores(tokens(question))
            by_head = sorted((j for j in range(len(self.heads)) if self.heads[j] in ok), key=lambda j: -hs[j])
            best += [self.heads[j] for j in by_head[:HEADING_SHORTLIST] if self.heads[j] not in best]
        return [(self.chunks[i], float(scores[i])) for i in best]

    def search(self, question: str, k: int = 5, score_fn=rerank.scores, regime: str | None = None) -> list[Hit]:
        if not self.chunks:
            return []
        pinned = self.named_sections(question)
        hits = [Hit(self.chunks[i], PINNED, 0.0, 0.0, rerank=PINNED) for i in pinned]
        cands = [(c, kw) for c, kw in self.candidates(question, regime=regime) if c.id not in {h.chunk.id for h in hits}]
        rr = score_fn(question, [c.text for c, _ in cands])
        ranked = sorted(zip(cands, rr), key=lambda x: -x[1])
        return (hits + [Hit(c, s, 0.0, kw, rerank=s) for (c, kw), s in ranked])[:k]


@lru_cache(maxsize=1)
def get_law_index() -> LawIndex:
    return LawIndex()


def has_laws() -> bool:
    return STORE.exists()


if __name__ == "__main__":
    build()
