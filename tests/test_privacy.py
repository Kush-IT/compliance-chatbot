import logging

from app.privacy import MaskFilter, mask


def test_identifiers_are_masked():
    q = ("My GSTIN 27AAPFU0939F1ZV and PAN AAPFU0939F, TAN MUMA12345B, Aadhaar 2345 6789 0123, call 98765 43210 "
         "or +91-9876543210, mail ravi.k@example.co.in, IFSC HDFC0001234, a/c 123456789012345, DIN: 01234567, "
         "CIN L17110MH1973PLC019786")
    m = mask(q)
    for secret in ("27AAPFU0939F1ZV", "AAPFU0939F", "MUMA12345B", "2345 6789 0123", "98765 43210", "9876543210",
                   "ravi.k@example.com", "HDFC0001234", "123456789012345", "01234567", "L17110MH1973PLC019786"):
        assert secret not in m, secret
    assert "[GSTIN]" in m and "[PAN]" in m and "[EMAIL]" in m and "[PHONE]" in m and "[CIN]" in m


def test_compliance_words_are_kept():
    q = ("When is GSTR-3B due for FY 2025-26? Form 24Q, section 194J, Notification 19/2021, late fee Rs 5,000, "
         "AY 2026-27, 31 March 2026, turnover Rs 50000000, rule 12A, para 26(6), 20250331")
    assert mask(q) == q


def test_log_lines_are_masked():
    rec = logging.LogRecord("x", logging.INFO, "f", 1, "question from %s: %s", ("ravi@example.com", "PAN AAPFU0939F"), None)
    MaskFilter().filter(rec)
    assert rec.getMessage() == "question from [EMAIL]: PAN [PAN]"


def test_question_log_is_masked_and_summarised(tmp_path):
    from datetime import date
    from app.speed import log_question, speed_summary
    log_question("PAN AAPFU0939F: when is ITR due?", "register", 0.4, folder=tmp_path)
    log_question("How many directors?", "documents", 22.0, folder=tmp_path)
    log_question("How many directors?", "documents", 0.0, cached=True, folder=tmp_path)
    log_question("Long one", "documents", 41.0, folder=tmp_path)
    text = next(tmp_path.glob("questions-*.jsonl")).read_text(encoding="utf-8")
    assert "AAPFU0939F" not in text and "[PAN]" in text
    assert speed_summary(tmp_path, [date.today()]) == {"count": 3, "median": 22.0, "p90": 41.0, "within_30s": 67}


def test_feedback_is_stored_masked(engine, monkeypatch):
    from fastapi.testclient import TestClient
    from sqlalchemy import select
    from app import api
    from app.facts.db import feedback
    monkeypatch.setattr(api, "db_engine", lambda: engine)
    r = TestClient(api.app).post("/feedback", json={"question": "GSTIN 27AAPFU0939F1ZV: GSTR-3B due?", "answer": "20th",
                                                    "source": "register", "rating": -1, "comment": "call me 9876543210"})
    assert r.status_code == 200
    with engine.connect() as conn:
        row = conn.execute(select(feedback)).one()
    assert row.question == "GSTIN [GSTIN]: GSTR-3B due?" and row.comment == "call me [PHONE]"


def test_model_never_sees_identifiers():
    from app.rag.answer import SYSTEM, build_prompt
    assert "[PAN]" in SYSTEM
    assert build_prompt("Directors needed? My PAN is AAPFU0939F", []).endswith("Question: Directors needed? My PAN is [PAN]\nAnswer:")
