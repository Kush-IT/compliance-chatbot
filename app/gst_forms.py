"""GSTR form names that are not GST returns (checked against the GST portal's list of returns, 14 Dec 2026)."""
import re

PORTAL_LIST = "https://tutorial.gst.gov.in/userguide/returns/index.htm"
EXISTING = {"1", "1A", "2", "2A", "2B", "3", "3A", "3B", "4", "4A", "5", "5A", "6", "6A", "7", "7A", "8", "9", "9A",
            "9B", "9C", "10", "11"}
GSTR = re.compile(r"\bgstr[\s-]*(\d{1,2}[a-z]?)\b", re.I)
SOURCE = {"n": 1, "doc": "GST portal user guide: Returns", "title": "GST portal user guide: list of returns",
          "link": PORTAL_LIST, "date": "read 14 Dec 2026", "as_of": "14 Dec 2026", "reviewed": False}


def unknown_form_answer(question: str) -> str | None:
    """'What is GSTR-12?': say plainly that no such return exists, instead of 'no verified answer'."""
    codes = [c.upper() for c in GSTR.findall(question)]
    missing = [c for c in codes if c not in EXISTING]
    if not codes or len(missing) != len(codes):
        return None
    names = ", ".join(f"GSTR-{c}" for c in missing)
    return (f"There is no GST return called {names}. The GST portal's list of returns runs from GSTR-1 to GSTR-11 "
            f"(with GSTR-1A, 2A, 2B, 3A, 3B, 4A, 5A, 6A, 7A, 9A and 9C; the CGST Rules also name GSTR-9B for e-commerce "
            f"operators), and no form by that name was found in the official sources checked [1].\n\nIf you meant a different form, name it and I will look it up.")
