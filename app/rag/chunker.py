"""Split knowledge files into small, self-describing chunks.

Each knowledge file starts with a header (Source:, Issuing body:, Date:, Link:, Area:, Note:),
then '# Title' sections with bullet points. A chunk is one section, or part of a long one,
prefixed with the title so it makes sense on its own.
"""
import re
from dataclasses import dataclass, field
from pathlib import Path

HEADER_RE = re.compile(r"^(Source|Issuing body|Date|Link|Area|Note):\s*(.*)$")
MAX_CHARS = 700


@dataclass
class Chunk:
    id: str
    text: str
    meta: dict = field(default_factory=dict)


def parse_header(lines: list[str]) -> tuple[dict, int]:
    meta, i = {}, 0
    while i < len(lines) and (HEADER_RE.match(lines[i]) or not lines[i].strip()):
        m = HEADER_RE.match(lines[i])
        if m:
            meta[m.group(1).lower().replace(" ", "_")] = m.group(2).strip()
        i += 1
    return meta, i


def _pack(items: list[str]) -> list[str]:
    """Group bullet lines into pieces of at most MAX_CHARS."""
    pieces, cur = [], ""
    for item in items:
        if cur and len(cur) + len(item) + 1 > MAX_CHARS:
            pieces.append(cur)
            cur = ""
        cur = f"{cur}\n{item}" if cur else item
    if cur:
        pieces.append(cur)
    return pieces


def chunk_text(text: str, doc_name: str) -> list[Chunk]:
    """Lines starting with '#' are titles, '-' lines are facts, a plain line ending in '.' is a scope note
    for the title (e.g. 'This file describes the Income-tax Act, 1961'), any other plain line is a subheading.
    Every chunk is prefixed with its title, subheading and scope note so it stands on its own."""
    lines = text.lstrip("\ufeff").splitlines()
    meta, start = parse_header(lines)
    title, sub, note = Path(doc_name).stem, "", ""
    sections: list[tuple[str, list[str]]] = []  # (prefix, fact lines)
    for raw in lines[start:]:
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            title, sub, note = line.lstrip("#").strip(), "", ""
            continue
        if line.startswith("-"):
            prefix = title + (f" > {sub}" if sub else "") + (f"\n{note}" if note else "")
            if not sections or sections[-1][0] != prefix:
                sections.append((prefix, []))
            sections[-1][1].append(line)
        elif line.endswith("."):
            note = f"{note} {line}".strip()
        else:
            sub = line
    chunks = []
    for prefix, items in sections:
        for piece in _pack(items):
            chunks.append(Chunk(
                id=f"{doc_name}#{len(chunks)}",
                text=f"{prefix}\n{piece}",
                meta={"doc": doc_name, "title": prefix.split("\n")[0], "source": meta.get("source", ""),
                      "link": meta.get("link", ""), "date": meta.get("date", ""), "area": meta.get("area", "")},
            ))
    return chunks


def chunk_dir(folder: Path) -> list[Chunk]:
    chunks = []
    for path in sorted(folder.glob("*.md")):
        chunks.extend(chunk_text(path.read_text(encoding="utf-8"), path.name))
    return chunks
