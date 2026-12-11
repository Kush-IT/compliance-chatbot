"""S4-1: text of each law PDF, page by page. Pages with no text layer but with images are OCR'd with Tesseract.
Results are cached in data/laws/text/ so later runs only redo changed files."""
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import pymupdf

from app.config import REPO_DIR

CACHE = REPO_DIR / "data" / "laws" / "text"
TESSERACT = shutil.which("tesseract") or r"C:\Program Files\Tesseract-OCR\tesseract.exe"
MIN_CHARS = 40   # fewer than this on a page with images: treat as scanned
OCR_DPI = 200


def ocr_page(page) -> str:
    png = page.get_pixmap(dpi=OCR_DPI).tobytes("png")
    out = subprocess.run([TESSERACT, "stdin", "stdout", "-l", "eng"], input=png, capture_output=True, timeout=180)
    return out.stdout.decode("utf-8", "replace")


def page_texts(path: Path, ocr=ocr_page, log=print) -> tuple[list[str], list[int]]:
    pages, ocr_pages = [], []
    with pymupdf.open(path) as doc:
        for i, page in enumerate(doc):
            text = page.get_text()
            if len(text.strip()) < MIN_CHARS and page.get_images():
                text = ocr(page)
                ocr_pages.append(i + 1)
            pages.append(text)
    if ocr_pages:
        log(f"  OCR on {len(ocr_pages)} page(s) of {path.name}")
    return pages, ocr_pages


def cache_key(path: Path) -> str:
    st = path.stat()
    return hashlib.sha1(f"{path.name}|{st.st_size}|{st.st_mtime_ns}".encode()).hexdigest()[:16]


def extract(path: Path, log=print) -> dict:
    CACHE.mkdir(parents=True, exist_ok=True)
    out = CACHE / (hashlib.sha1(path.name.encode()).hexdigest()[:16] + ".json")
    key = cache_key(path)
    if out.exists():
        cached = json.loads(out.read_text(encoding="utf-8"))
        if cached.get("key") == key:
            return cached
    pages, ocr_pages = page_texts(path, log=log)
    record = {"file": path.name, "key": key, "pages": pages, "ocr_pages": ocr_pages}
    out.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    return record
