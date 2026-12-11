from datetime import date
from pathlib import Path

import pytest

from app.facts.answer import answer_question
from app.facts.matcher import form_keys

TODAY = date(2026, 12, 10)


def test_form_keys():
    assert form_keys("GSTR-3B") == {"gstr3b"}
    assert "form138" in form_keys("Form 138 (salary) / 140 (residents)")
    assert form_keys("—") == set() and form_keys(None) == set()


@pytest.mark.parametrize("question,row_id", [
    ("When is GSTR-3B due?", 6),
    ("gstr 3b due date for QRMP quarterly filers", 7),
    ("GSTR-3B late fee", 8),
    ("AOC-4 due date", 36),
    ("DIR-3 KYC deadline", 41),
    ("professional tax", 67),
])
def test_picks_right_row(rows, question, row_id):
    assert answer_question(question, rows, TODAY).row_id == row_id


def test_no_match(rows):
    a = answer_question("What is the capital of France?", rows, TODAY)
    assert not a.matched and a.row_id is None


def test_relief_shown_while_running(rows):
    text = answer_question("AOC-4 due date", rows, TODAY).text
    assert "no additional fees up to 31 Dec 2026" in text


def test_relief_hidden_after_it_ends(rows):
    text = answer_question("AOC-4 due date", rows, date(2027, 1, 5)).text
    assert "no additional fees" not in text
    assert "relief ended on 31 Dec 2026" in text


def test_old_regime_flagged_and_current_linked(rows):
    a = answer_question("when to file 24Q", rows, TODAY)
    assert a.row_id == 23
    assert "applied until 31 May 2026" in a.text
    assert any(r["id"] == 24 for r in a.related)


def test_uncollected_row_is_flagged(rows):
    text = answer_question("DIR-3 KYC deadline", rows, TODAY).text
    assert "no verified due date" in text and "Caution" in text


def test_answer_cites_source(rows):
    assert answer_question("When is GSTR-3B due?", rows, TODAY).citations == ["https://example.gov.in/6"]


REAL = Path(__file__).resolve().parents[1] / "data" / "register" / "register.xlsx"


@pytest.mark.skipif(not REAL.exists(), reason="real register not present")
def test_real_register_smoke(engine):
    from app.facts.db import load_rows
    from app.facts.importer import import_register

    assert import_register(REAL, engine) >= 60
    real = load_rows(engine)
    expect = {"When is GSTR-3B due?": 6, "GSTR-1 due date": 2, "MGT-7 last date": 37,
              "EPF contribution payment due date": 50, "ESI payment due date": 57, "professional tax": 67}
    got = {q: answer_question(q, real, TODAY).row_id for q in expect}
    assert got == expect
