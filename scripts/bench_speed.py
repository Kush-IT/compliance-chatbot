"""Phase 1 benchmark, no language model needed (S7-3).

  python scripts/bench_speed.py

For each Q&A pair: retrieval time; whether the expected numbers are in the top 3 / top 2 passages; and the best
quotable sentence with its reranker score, so the quote-first threshold can be chosen on data, not by guess.
Writes data/eval/<timestamp>-bench-speed.json.
"""
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from app import pipeline  # noqa: E402
from app.rag import answer as rag  # noqa: E402
from app.rag.quote import best_sentence  # noqa: E402

QA = REPO / "data" / "knowledge" / "Compliance Dataset Final" / "qa_pairs.jsonl"
NUM = re.compile(r"\d+(?:[.,]\d+)*")
YEARS = re.compile(r"^(19|20)\d\d$")


def numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in NUM.findall(text or "")} - {"1", "2", "3"}


def main() -> None:
    qa = [json.loads(x) for x in QA.read_text(encoding="utf-8").splitlines() if x.strip()]
    pipeline.document_hits("warm up")  # load indexes once, not inside the first timing
    rows = []
    for q in qa:
        t = time.perf_counter()
        hits = pipeline.document_hits(q["question"], k=3)
        t_ret = time.perf_counter() - t
        want = {n for n in numbers(q["answer"]) if not YEARS.match(n)}
        text3 = "\n".join(h.chunk.text for h in hits)
        text2 = "\n".join(h.chunk.text for h in hits[:2])
        t = time.perf_counter()
        best = best_sentence(q["question"], hits) if rag.passes_gate(hits) else None
        t_quote = time.perf_counter() - t
        row = {"id": q["id"], "type": q["answer_type"], "question": q["question"],
               "retrieve_s": round(t_ret, 2), "quote_s": round(t_quote, 2), "gate": rag.passes_gate(hits),
               "doc_in_top3": q["source_document"] in [h.chunk.meta.get("doc") for h in hits],
               "doc_in_top2": q["source_document"] in [h.chunk.meta.get("doc") for h in hits[:2]],
               "want_numbers": sorted(want),
               "numbers_in_top3": bool(want) and want <= numbers(text3),
               "numbers_in_top2": bool(want) and want <= numbers(text2),
               "quote": best[1] if best else None, "quote_score": round(best[2], 3) if best else None,
               "quote_numbers_ok": bool(best) and bool(want) and want <= numbers(best[1])}
        rows.append(row)
        print(f"#{q['id']:>2} {row['retrieve_s']:5.1f}s score={row['quote_score']} ok={row['quote_numbers_ok']}"
              f"  {q['question'][:60]}", flush=True)

    out = REPO / "data" / "eval" / f"{datetime.now():%Y%m%d-%H%M}-bench-speed.json"
    out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    ans = [r for r in rows if r["type"] == "Answerable"]
    neg = [r for r in rows if r["type"] != "Answerable"]
    with_nums = [r for r in ans if r["want_numbers"]]
    print(f"\nRetrieval: avg {sum(r['retrieve_s'] for r in rows) / len(rows):.1f}s per question")
    print(f"Right document in top 3 / top 2: {sum(r['doc_in_top3'] for r in ans)} / {sum(r['doc_in_top2'] for r in ans)}"
          f" of {len(ans)}")
    print(f"All expected numbers in top 3 / top 2: {sum(r['numbers_in_top3'] for r in with_nums)} / "
          f"{sum(r['numbers_in_top2'] for r in with_nums)} of {len(with_nums)}")
    print("\nQuote-first threshold sweep (answerable with numbers: quoted / correct; not-in-documents: wrongly quoted)")
    for th in (0.5, 0.6, 0.7, 0.8, 0.85, 0.9, 0.95):
        fired = [r for r in with_nums if r["quote_score"] is not None and r["quote_score"] >= th]
        bad_neg = [r for r in neg if r["quote_score"] is not None and r["quote_score"] >= th]
        print(f"  >= {th:.2f}: quoted {len(fired):>2}, correct {sum(r['quote_numbers_ok'] for r in fired):>2}, "
              f"wrong on not-in-documents {len(bad_neg)}/{len(neg)}")
    print(f"Details: {out}")


if __name__ == "__main__":
    main()
