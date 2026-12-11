"""Build the upload bundle for the Colab fine-tune (notebooks/finetune_colab.ipynb).

For each sampled "gold" chunk (a knowledge-file passage or a law section) it stores up to 3 look-alike chunks from
the same index, found by keyword search, as distractors. In Colab a teacher model writes questions from the gold
chunk only; the training prompt then shows gold + distractors in random order, exactly as the bot's prompt does, so
the model learns to pick and cite the right source, and to answer NOT_FOUND when only distractors are shown.

The 73 acceptance questions go in the bundle only so the notebook can drop any training question that looks like one
of them: they are the test, and must never be trained on.

    python scripts/make_train_bundle.py [--laws 700] [--seed 7]
Output: data/finetune/finetune_bundle.zip
"""
import argparse
import json
import random
import sys
import zipfile
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

OUT = REPO / "data" / "finetune"
QA = REPO / "data" / "knowledge" / "Compliance Dataset Final" / "qa_pairs.jsonl"
GOLD_CHARS = (250, 1600)   # a gold passage long enough to ask about, short enough to fit with 3 distractors
DISTRACTOR_CHARS = 900     # the bot also trims long passages (app.speed.TRIM_OVER)
DISTRACTORS = 3


def item(chunk) -> dict:
    return {"id": chunk.id, "source": chunk.meta.get("source", ""), "date": chunk.meta.get("date", ""),
            "text": chunk.text}


def short(d: dict) -> dict:
    t = d["text"]
    return {**d, "text": t if len(t) <= DISTRACTOR_CHARS else t[:DISTRACTOR_CHARS].rsplit(" ", 1)[0] + " [...]"}


def knowledge_items() -> list[dict]:
    from app.rag.retrieve import get_index

    idx = get_index()
    out = []
    for c in idx.chunks:
        query = " ".join(c.text.splitlines()[:2])
        near = [idx.by_id[cid] for cid, _ in idx.keyword_search(query, DISTRACTORS + 6) if cid != c.id]
        near = [x for x in near if x.meta.get("doc") != c.meta.get("doc")][:DISTRACTORS]
        out.append({"kind": "knowledge", "gold": item(c), "distractors": [short(item(x)) for x in near],
                    "questions": 3})
    return out


def law_items(n: int, rng: random.Random) -> list[dict]:
    from app.laws.index import get_law_index

    idx = get_law_index()
    pool = [i for i, c in enumerate(idx.chunks)
            if GOLD_CHARS[0] <= len(c.text) <= GOLD_CHARS[1] and c.meta.get("part", 0) <= 1]
    by_doc = defaultdict(list)
    for i in pool:
        by_doc[idx.chunks[i].meta["doc"]].append(i)
    # Even spread over the Acts and Rules, so one long Act does not crowd out the others.
    per_doc = max(1, n // max(1, len(by_doc)))
    picked = []
    for doc, ids in sorted(by_doc.items()):
        picked += rng.sample(ids, min(per_doc, len(ids)))
    rest = [i for i in pool if i not in set(picked)]
    picked += rng.sample(rest, max(0, min(n - len(picked), len(rest))))
    out = []
    for i in picked[:n]:
        c = idx.chunks[i]
        heading = c.meta.get("heading") or ""
        query = f"{heading} {c.text[:300]}"
        cands = [idx.chunks[j] for j, _ in sorted(enumerate(idx.bm25.get_scores(_tokens(query))),
                                                  key=lambda x: -x[1])[:25]]
        near, seen = [], {(c.meta.get("doc"), c.meta.get("section"))}
        for x in cands:  # one chunk per section, and never the gold passage's own section
            key = (x.meta.get("doc"), x.meta.get("section"))
            if key not in seen and len(near) < DISTRACTORS:
                near.append(x)
                seen.add(key)
        out.append({"kind": "law", "gold": item(c), "distractors": [short(item(x)) for x in near], "questions": 1})
    return out


def _tokens(text: str) -> list[str]:
    from app.rag.index import tokens

    return tokens(text)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--laws", type=int, default=700, help="law sections to sample")
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()
    import logging

    logging.disable(logging.INFO)
    from app.rag.answer import SYSTEM

    rng = random.Random(args.seed)
    items = knowledge_items() + law_items(args.laws, rng)
    tests = [json.loads(x)["question"] for x in QA.read_text(encoding="utf-8").splitlines() if x.strip()]
    OUT.mkdir(parents=True, exist_ok=True)
    zpath = OUT / "finetune_bundle.zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("items.jsonl", "\n".join(json.dumps(x, ensure_ascii=False) for x in items))
        z.writestr("test_questions.json", json.dumps(tests, ensure_ascii=False, indent=1))
        z.writestr("system.txt", SYSTEM)
    kinds = defaultdict(int)
    for x in items:
        kinds[x["kind"]] += 1
    print(f"{len(items)} passages ({dict(kinds)}), {len(tests)} test questions held out -> {zpath} "
          f"({zpath.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
