"""Mask personal data in text stored before S7-2 (ratings, live-website answers, question logs).

  python scripts/mask_stored.py          show how many stored entries would change (no changes made)
  python scripts/mask_stored.py --apply  mask them (cannot be undone; take a backup first)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select, update  # noqa: E402

from app.config import REPO_DIR, settings  # noqa: E402
from app.facts.db import feedback, get_engine, web_review  # noqa: E402
from app.privacy import mask  # noqa: E402


def main(apply: bool) -> None:
    engine = get_engine(settings.database_url)
    total = 0
    for table, cols in ((feedback, ("question", "comment")), (web_review, ("question",))):
        with engine.connect() as conn:
            rows = conn.execute(select(table.c.id, *[table.c[c] for c in cols])).fetchall()
        changes = [(r.id, {c: mask(getattr(r, c)) for c in cols if mask(getattr(r, c)) != getattr(r, c)}) for r in rows]
        changes = [(i, v) for i, v in changes if v]
        total += len(changes)
        print(f"{table.name}: {len(changes)} of {len(rows)} entries contain personal data")
        if apply and changes:
            with engine.begin() as conn:
                for i, values in changes:
                    conn.execute(update(table).where(table.c.id == i).values(**values))
    for f in sorted((REPO_DIR / "data" / "logs").glob("questions-*.jsonl")):
        text = f.read_text(encoding="utf-8")
        if mask(text) != text:
            total += 1
            print(f"{f.name}: contains personal data")
            if apply:
                f.write_text(mask(text), encoding="utf-8")
    print(("Masked." if apply else "Nothing changed; run with --apply to mask.") if total else "Nothing to mask.")


if __name__ == "__main__":
    main("--apply" in sys.argv)
