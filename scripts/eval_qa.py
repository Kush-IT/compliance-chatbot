"""Score the chatbot on the Q&A pairs (S2-4).

  python scripts/eval_qa.py                 retrieval only: is the right document in the top 3? (about 1 minute)
  python scripts/eval_qa.py --generate      full answers with Llama (about 1 minute per question on this laptop)
  python scripts/eval_qa.py --generate --ids 1,5,60

Results are written to data/eval/<timestamp>.csv.
"""
import argparse
import csv
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from app.rag import answer as rag  # noqa: E402
from app.rag.retrieve import get_index, search  # noqa: E402

QA = REPO / "data" / "knowledge" / "Compliance Dataset Final" / "qa_pairs.jsonl"
NUM = re.compile(r"\d+(?:[.,]\d+)*")


def numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in NUM.findall(text)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--generate", action="store_true", help="also generate answers with the model")
    ap.add_argument("--ids", help="comma-separated question ids to run")
    ap.add_argument("--limit", type=int)
    args = ap.parse_args()

    qa = [json.loads(line) for line in QA.read_text(encoding="utf-8").splitlines() if line.strip()]
    if args.ids:
        wanted = {int(x) for x in args.ids.split(",")}
        qa = [q for q in qa if q["id"] in wanted]
    if args.limit:
        qa = qa[: args.limit]

    index = get_index()
    results = []
    for q in qa:
        start = time.time()
        hits = search(q["question"], index=index)
        docs = [h.chunk.meta["doc"] for h in hits]
        expect_found = q["answer_type"] == "Answerable"
        row = {"id": q["id"], "type": q["answer_type"], "question": q["question"],
               "expected_doc": q["source_document"], "top1": docs[0] if docs else "",
               "doc_in_top3": q["source_document"] in docs, "top_similarity": round(max(h.similarity for h in hits), 3)}
        if args.generate:
            a = rag.answer(q["question"], hits)
            want_nums = numbers(q["answer"])
            got_nums = numbers(a.text)
            row.update({
                "found": a.found, "reason": a.reason, "answer": a.text,
                "cites_expected_doc": any(s["doc"] == q["source_document"] for s in a.sources) if a.found else False,
                "number_recall": round(len(want_nums & got_nums) / len(want_nums), 2) if want_nums else "",
                "correct_found_decision": a.found == expect_found,
                "seconds": round(time.time() - start, 1),
            })
            print(f"#{q['id']:>2} {'OK ' if row['correct_found_decision'] else 'BAD'} found={a.found} "
                  f"{row['seconds']}s  {q['question'][:60]}", flush=True)
        results.append(row)

    out_dir = REPO / "data" / "eval"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{datetime.now():%Y%m%d-%H%M}{'-generate' if args.generate else '-retrieval'}.csv"
    with out.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(results[0]))
        w.writeheader()
        w.writerows(results)

    ans = [r for r in results if r["type"] == "Answerable"]
    neg = [r for r in results if r["type"] != "Answerable"]
    print(f"\nQuestions: {len(results)} ({len(ans)} answerable, {len(neg)} not-in-documents)")
    if ans:
        print(f"Right document ranked first: {sum(r['top1'] == r['expected_doc'] for r in ans)}/{len(ans)}")
        print(f"Right document in top 3:     {sum(r['doc_in_top3'] for r in ans)}/{len(ans)}")
    if args.generate:
        if ans:
            print(f"Answered (not refused):      {sum(r['found'] for r in ans)}/{len(ans)}")
            print(f"Cited the expected document: {sum(r['cites_expected_doc'] for r in ans)}/{len(ans)}")
            recalls = [r["number_recall"] for r in ans if r["number_recall"] != "" and r["found"]]
            if recalls:
                print(f"Key numbers kept (avg):      {sum(recalls) / len(recalls):.0%}")
        if neg:
            print(f"Correctly said not found:    {sum(not r['found'] for r in neg)}/{len(neg)}")
        print(f"Average time per question:   {sum(r['seconds'] for r in results) / len(results):.0f}s")
    print(f"Details: {out}")


if __name__ == "__main__":
    main()
