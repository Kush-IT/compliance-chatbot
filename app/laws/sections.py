"""S4-2: split Acts and Rules into sections (or rules, paragraphs, forms), each chunk tagged with law, regime,
as-of date and PDF page. Contents pages ("arrangement of sections") and amendment footnotes are skipped."""
import re

from app.laws.catalog import LawDoc
from app.rag.chunker import Chunk

MAX_CHARS = 1400
BOILERPLATE = re.compile(
    r"^(\d{1,4}|\*|page \d+ of \d+|income tax department|ministry of finance, government of india"
    r"|downloaded/printed on .*|the gazette of india\s*:?\s*extraordinary.*|\[part ii.*\]|_{3,})$", re.I)
CANDIDATE = re.compile(r"^(?:\d{0,2}\[)?(\d{1,3})([A-Z]{0,5})\.\s+(\S.*)$")
FOOTNOTE = re.compile(r"^\d{1,3}\.\s+(subs|ins|omitted|the words|vide|added|renumbered|w\.e\.f|clause|sub-sections?"
                      r"|re-?numbered|earlier|prior to|the explanation|explanation|section \d+\w* (re)?numbered)\b", re.I)
AMENDMENT_NOTE = re.compile(r"\bby (the )?(act|s\.|notification|finance act)\b.{0,40}\d{4}|w\.e\.f\.|\bibid\b", re.I)
HEADING_INLINE = re.compile(r"^(.{3,200}?)\.\s*[-\u2014\u2013\u2015]+\s*(.*)$")
MAX_GAP_STRONG = 60  # "N. Heading.—" is a sure section start, so omitted blocks (e.g. ss. 256-272) may be skipped
CHAPTER = re.compile(r"^CHAPTER\s+[IVXLC]+[A-Z]*\b.*$")
SCHEDULE = re.compile(r"^(THE\s+)?((FIRST|SECOND|THIRD|FOURTH|FIFTH|SIXTH|SEVENTH|EIGHTH|NINTH|TENTH|ELEVENTH|TWELFTH"
                      r"|THIRTEENTH|FOURTEENTH|FIFTEENTH|SIXTEENTH)\s+)?SCHEDULE\b.{0,60}$")
FORM = re.compile(r"^FORM\s+(GST\s+)?[A-Z]{2,8}[- ]?\d{1,3}[A-Z]?\b.{0,40}$", re.I)
MAX_GAP = 12


def unit_label(kind: str) -> str:
    return {"Rules": "Rule", "Scheme": "Paragraph", "Regulations": "Regulation"}.get(kind, "Section")


DEVANAGARI = re.compile("[\u0900-\u097F]")


def clean_lines(text: str) -> list[str]:
    """Drop page numbers, running headers and Hindi lines (bilingual Gazette copies repeat the English)."""
    text = re.sub("\ufffd+", "-", text)
    out = []
    for x in text.splitlines():
        x = x.strip()
        if x and not BOILERPLATE.match(x) and len(DEVANAGARI.findall(x)) < 0.3 * len(x):
            out.append(x)
    return out


def is_strong(line: str) -> bool:
    m = CANDIDATE.match(line)
    return bool(m and HEADING_INLINE.match(m.group(3)) and not AMENDMENT_NOTE.search(line[:120]))


def is_note(line: str) -> bool:
    return bool(FOOTNOTE.match(line) or (AMENDMENT_NOTE.search(line) and not is_strong(line)))


def is_contents_page(lines: list[str]) -> bool:
    """A contents page lists many short 'N. Heading.' lines and has (almost) no section text."""
    cands = [x for x in lines if CANDIDATE.match(x)]
    toc = [x for x in cands if len(x) < 110 and x.endswith(".") and not is_strong(x) and not is_note(x)]
    return len(toc) >= 8 and len(toc) >= 0.6 * len(cands) and sum(map(is_strong, cands)) <= 2


def looks_like_heading(line: str) -> bool:
    """A marginal heading printed on its own line before 'N. (1) ...', e.g. 'Short title, extent and commencement.'"""
    return (bool(line) and len(line) <= 150 and line[0].isupper() and line.endswith(".")
            and not re.match(r"(Provided|Explanation|Illustration|Note)\b", line) and not CANDIDATE.match(line))


def _key(num: str, suffix: str) -> tuple[int, str]:
    return int(num), suffix


def split_units(pages: list[str]) -> list[dict]:
    """Units: {"label": "26" or "Schedule ..." or "Form ...", "heading", "chapter", "page", "lines"}."""
    units, cur, cur_key, chapter, pending_chapter = [], None, None, "", False
    prev_line = ""
    for pno, text in enumerate(pages, 1):
        lines = clean_lines(text)
        if is_contents_page(lines):
            continue
        for line in lines:
            if pending_chapter:  # the line after "CHAPTER V" is its title
                chapter, pending_chapter = f"{chapter} {line.title()}" if len(line) < 120 else chapter, False
            if CHAPTER.match(line):
                chapter, pending_chapter = line.split()[0].title() + " " + line.split()[1], True
                continue
            m = CANDIDATE.match(line)
            new = None
            if m and not is_note(line):
                key = _key(m.group(1), m.group(2))
                gap = MAX_GAP_STRONG if is_strong(line) else MAX_GAP
                if (cur_key is None and key[0] <= 3) or (cur_key is not None and key > cur_key and key[0] - cur_key[0] <= gap):
                    rest = m.group(3)
                    h = HEADING_INLINE.match(rest)
                    if h:
                        heading = h.group(1)
                    elif rest.startswith("(") and looks_like_heading(prev_line):
                        heading = prev_line.rstrip(".")
                    else:
                        heading = re.split(r"[.:]", rest, maxsplit=1)[0][:90]
                    new = {"label": m.group(1) + m.group(2), "heading": heading, "chapter": chapter, "page": pno}
                    cur_key = key
            elif SCHEDULE.match(line) and line.isupper():
                new = {"label": "Schedule", "heading": line.title(), "chapter": "", "page": pno}
            elif FORM.match(line) and cur is not None and len(line) < 60:
                new = {"label": "Form", "heading": line, "chapter": "", "page": pno}
            if new:
                if cur and cur["lines"] and new["heading"] and cur["lines"][-1].rstrip(".") == new["heading"]:
                    cur["lines"].pop()  # the marginal heading belongs to the next section
                cur = {**new, "lines": []}
                units.append(cur)
            if cur is None:
                cur = {"label": "", "heading": "", "chapter": "", "page": pno, "lines": []}
                units.append(cur)
            cur["lines"].append(line)
            prev_line = line
    return [u for u in units if sum(len(x) for x in u["lines"]) > 30]


def _pieces(lines: list[str], limit: int) -> list[str]:
    out, buf, size = [], [], 0
    for line in lines:
        if buf and size + len(line) > limit:
            out.append("\n".join(buf))
            buf, size = [], 0
        buf.append(line[:limit])
        size += len(line) + 1
    if buf:
        out.append("\n".join(buf))
    return out


def chunks_for(doc: LawDoc, slug: str, pages: list[str]) -> list[Chunk]:
    label = unit_label(doc.kind)
    chunks = []
    for u in split_units(pages):
        if u["label"] in ("Schedule", "Form"):
            name, short = u["heading"], u["heading"]
        elif u["label"]:
            name = f"{label} {u['label']}" + (f". {u['heading']}" if u["heading"] else "")
            short = f"{'r.' if label == 'Rule' else 'para.' if label == 'Paragraph' else 'reg.' if label == 'Regulation' else 's.'} {u['label']}"
        else:
            name, short = "Preamble / text", ""
        header = f"{doc.title} [{doc.regime}; {doc.as_of}]" + (f" > {u['chapter']}" if u["chapter"] else "") + f" > {name}"
        for i, piece in enumerate(_pieces(u["lines"], MAX_CHARS)):
            cid = f"{slug}#{len(chunks)}"
            chunks.append(Chunk(cid, f"{header}\n{piece}", {
                "doc": doc.file, "source": f"{doc.title}" + (f", {short}" if short else "") + f" (PDF p. {u['page']})",
                "link": doc.link, "date": f"{doc.as_of}; {doc.regime}", "regime": doc.regime, "area": doc.area,
                "kind": doc.kind, "jurisdiction": doc.jurisdiction, "section": u["label"], "heading": u["heading"],
                "page": u["page"], "part": i}))
    return chunks
