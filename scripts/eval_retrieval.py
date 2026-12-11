"""Retrieval eval across all sources (knowledge files, saved official pages, Acts/Rules), no answer generation.

  python scripts/eval_retrieval.py            both question sets, about 10-15 minutes

- 73 knowledge-file questions (qa_pairs.jsonl): is the expected knowledge file in the top 3 / top 5?
- 30 law questions (eval/law_questions.jsonl): is the expected law and section in the top 5? (S4 demo: >= 90%)
- "not in documents" questions: best reranker score, to set MIN_RERANK.
Scores are saved, and the knowledge-file head start is re-tried at several values without re-running the search.
"""
import json
import sys
import time
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from app import pipeline  # noqa: E402

QA = REPO / "data" / "knowledge" / "Compliance Dataset Final" / "qa_pairs.jsonl"
LAWQ = REPO / "eval" / "law_questions.jsonl"


def pool_rows(question: str) -> list[dict]:
    from app.rag.retrieve import search
    kf_ids = {h.chunk.id for h in search(question, 5)}
    return [{"id": h.chunk.id, "doc": h.chunk.meta.get("doc"), "source": h.chunk.meta.get("source"),
             "section": h.chunk.meta.get("section"), "rerank": h.rerank or 0.0, "kf": h.chunk.id in kf_ids}
            for h in pipeline.ranked_pool(question)]


def order(rows: list[dict], boost: float) -> list[dict]:
    return sorted(rows, key=lambda r: -(r["rerank"] + (boost if r["kf"] else 0.0)))


def main() -> None:
    qa = [json.loads(x) for x in QA.read_text(encoding="utf-8").splitlines() if x.strip()]
    laws = [json.loads(x) for x in LAWQ.read_text(encoding="utf-8").splitlines() if x.strip()]
    results, t0 = [], time.time()
    for q in qa:
        results.append({"set": "kf", **q, "pool": pool_rows(q["question"])})
    for q in laws:
        results.append({"set": "law", **q, "pool": pool_rows(q["question"])})
    out = REPO / "data" / "eval" / f"{datetime.now():%Y%m%d-%H%M}-retrieval-all.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(results)} questions in {time.time() - t0:.0f}s; saved {out}\n")
    report(results)


def law_hit(r: dict, q: dict) -> bool:
    return (r["source"] or "").startswith(q["law"]) and r["section"] == q["section"]


def report(results: list[dict]) -> None:
    ans = [r for r in results if r["set"] == "kf" and r["answer_type"] == "Answerable"]
    neg = [r for r in results if r["set"] == "kf" and r["answer_type"] != "Answerable"]
    law = [r for r in results if r["set"] == "law"]
    for boost in (0.0, 0.04, 0.08, 0.15, 0.3):
        top3 = sum(q["source_document"] in [x["doc"] for x in order(q["pool"], boost)[:3]] for q in ans)
        top5 = sum(q["source_document"] in [x["doc"] for x in order(q["pool"], boost)[:5]] for q in ans)
        law5 = sum(any(law_hit(x, q) for x in order(q["pool"], boost)[:5]) for q in law)
        law3 = sum(any(law_hit(x, q) for x in order(q["pool"], boost)[:3]) for q in law)
        print(f"head start {boost:4}: knowledge files top3 {top3}/{len(ans)}, top5 {top5}/{len(ans)} | "
              f"laws top3 {law3}/{len(law)}, recall@5 {law5}/{len(law)} ({law5 / len(law):.0%})")
    print("\nNot-in-documents questions, best reranker score:", [round(max((x["rerank"] for x in q["pool"]), default=0), 3) for q in neg])
    print("Answerable questions, lowest best score:", sorted(round(max((x["rerank"] for x in q["pool"]), default=0), 3) for q in ans + law)[:8])
    missed = [q for q in law if not any(law_hit(x, q) for x in order(q["pool"], 0.08)[:5])]
    for q in missed:
        print(f"\nMISSED law #{q['id']} {q['question']}  (want {q['law']} s.{q['section']})")
        for x in order(q["pool"], 0.08)[:3]:
            print(f"   {x['rerank']:.3f} {x['source']}")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        report(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")))
    else:
        main()
