"""MCA manual drop (S6): some official sites refuse automated access (mca.gov.in answers 403, also
incometaxindia.gov.in, gst.gov.in, labour.gov.in). The bot never works around that. Instead, save a document
you downloaded yourself into a folder per site, and the daily job picks it up:

    data/manual/mca/Circular-03-2026.pdf
    data/manual/mca/Circular-03-2026.pdf.url     optional: one line, the official address of the document

Supported: .pdf (scanned pages are OCR'd), .html/.htm, .txt. Like crawled pages, a dropped document goes to
quarantine and is used only after the expert approves it on the review page.
"""
import hashlib
import json
from pathlib import Path

from app.config import REPO_DIR
from app.web.crawl import save

DROP = REPO_DIR / "data" / "manual"
DONE = DROP / "processed.json"   # {path: file hash}, so a file is queued once (again if you replace it)
TYPES = {".pdf", ".html", ".htm", ".txt"}


def _text(path: Path) -> str:
    if path.suffix.lower() == ".pdf":
        from app.laws.extract import page_texts

        texts, _ = page_texts(path, log=lambda *_: None)
        return "\n".join(texts)
    raw = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix.lower() in (".html", ".htm"):
        from app.web.official import html_to_text

        return html_to_text(raw)[1]
    return raw


def ingest(drop: Path | None = None, log=print) -> list[dict]:
    """Queue new or replaced files from the drop folders. Returns changes in the crawler's format."""
    drop = drop or DROP
    done_file = drop / DONE.name
    done = json.loads(done_file.read_text(encoding="utf-8")) if done_file.exists() else {}
    changes = []
    for path in sorted(p for p in drop.glob("*/*") if p.is_file() and p.suffix.lower() in TYPES):
        key = path.relative_to(drop).as_posix()
        digest = hashlib.sha1(path.read_bytes()).hexdigest()
        if done.get(key) == digest:
            continue
        text = _text(path).strip()
        if len(text) < 40:
            log(f"[manual] {key}: no readable text, skipped")
            continue
        link_file = path.with_name(path.name + ".url")
        link = link_file.read_text(encoding="utf-8").strip() if link_file.exists() else ""
        site = path.parent.name
        url = link if link.startswith("https://") else f"manual://{key}"
        page = {"url": url, "title": path.stem.replace("_", " "), "text": text}
        result = save(page, f"manual-{site}", hold=True)
        done[key] = digest
        if result["status"] != "same":
            changes.append({**page, "site": f"manual-{site}", **result})
            log(f"[manual] {key}: queued for review")
    if done:
        done_file.write_text(json.dumps(done, indent=1), encoding="utf-8")
    return changes
