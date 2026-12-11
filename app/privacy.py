"""S7-2: mask personal and business identifiers before anything is written to a log or stored for review.
Questions are still answered from the full text; only what is kept on disk is masked.

Masked: GSTIN, PAN, TAN, CIN, Aadhaar, UAN and other 12-digit numbers, mobile numbers, e-mail addresses,
IFSC codes, bank-account-like digit runs (9-18 digits) and numbers labelled DIN, UAN, ESIC or account.
Kept: form names (GSTR-3B, Form 24Q), sections, notification numbers (19/2021), years and amounts (Rs 5,000).
"""
import logging
import re

PATTERNS = [  # order matters: longer identifiers first
    ("[GSTIN]", re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b", re.I)),
    ("[CIN]", re.compile(r"\b[LU]\d{5}[A-Z]{2}\d{4}[A-Z]{3}\d{6}\b", re.I)),
    ("[EMAIL]", re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")),
    ("[IFSC]", re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b")),
    ("[PAN]", re.compile(r"\b[A-Z]{3}[PCHFATBLJG][A-Z]\d{4}[A-Z]\b", re.I)),
    ("[TAN]", re.compile(r"\b[A-Z]{4}\d{5}[A-Z]\b")),
    ("[LABELLED-NUMBER]", re.compile(r"\b(?:DIN|UAN|ESIC?|IP|account|a/c|acct)\s*(?:no\.?|number|#)?\s*[:\-]?\s*\d{6,18}\b", re.I)),
    ("[AADHAAR]", re.compile(r"\b[2-9]\d{3}[\s-]?\d{4}[\s-]?\d{4}\b")),
    ("[PHONE]", re.compile(r"(?<![\d/])(?:\+91[\s-]?|0)?[6-9]\d{4}[\s-]?\d{5}\b")),
    ("[NUMBER]", re.compile(r"(?<![\d/.,])\d{9,18}\b")),
]


def mask(text: str | None) -> str | None:
    if not text:
        return text
    for label, rx in PATTERNS:
        text = rx.sub(label, text)
    return text


class MaskFilter(logging.Filter):
    """Masks every log line that passes through a handler it is attached to."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
        except Exception:
            return True
        masked = mask(msg)
        if masked != msg:
            record.msg, record.args = masked, ()
        return True


def install_log_masking() -> None:
    f = MaskFilter()
    for name in ("", "uvicorn", "uvicorn.error", "uvicorn.access", "fastapi"):
        logger = logging.getLogger(name)
        logger.addFilter(f)
        for h in logger.handlers:
            h.addFilter(f)
