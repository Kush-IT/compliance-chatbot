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
    ("GSTR-3B late fee", 6),            # the per-return caps (Notification 19/2021)
    ("GSTR-3B daily late fee", 8),
    ("maximum late fee for a nil GSTR-3B", 6),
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


def test_register_follows_the_act_and_named_section():
    from app.facts.matcher import row_regimes
    from app.laws.catalog import IT_NEW, IT_OLD
    assert row_regimes({"act": "IT Act 1961 (FY 2025-26 and earlier)"}) == {IT_OLD}
    assert row_regimes({"act": "IT Act 1961 / IT Act 2025"}) == {IT_OLD, IT_NEW}
    assert row_regimes({"act": "CGST Act 2017"}) == set()
    rows = [{"id": 1, "area": "TDS / Income tax", "compliance": "Quarterly TDS statement", "form": "24Q / 26Q",
             "act": "IT Act 1961 (FY 2025-26 and earlier)", "due_rule": "31 Jul", "valid_until_date": date(2026, 5, 31)},
            {"id": 2, "area": "TDS / Income tax", "compliance": "Quarterly TDS statement", "form": "Form 138",
             "act": "IT Act 2025 (TY 2026-27 onward)", "due_rule": "31 Jul"},
            {"id": 3, "area": "TDS / Income tax", "compliance": "Challan-cum-statement (property)", "form": "26QB",
             "act": "IT Act 1961 (FY 2025-26 and earlier)", "law_section": "IT Act 1961 s.194-IA",
             "due_rule": "Within 30 days", "valid_until_date": date(2026, 3, 31)},
            {"id": 4, "area": "TDS / Income tax", "compliance": "TDS deposit", "form": "Challan",
             "act": "IT Act 1961 (FY 2025-26 and earlier)", "due_rule": "7th", "valid_until_date": date(2026, 3, 31)}]
    q = "What are the due dates for quarterly TDS statements?"
    assert answer_question(q, rows, TODAY, regime=IT_OLD).row_id == 1
    assert answer_question(q, rows, TODAY, regime=IT_NEW).row_id == 2
    a = answer_question(q, rows, TODAY, regime=IT_OLD)
    assert "check the current rule" not in a.text  # an old rule is the right one for an old period
    assert answer_question("Deposit deadline for TDS on property under section 194-IA?", rows, TODAY,
                           regime=IT_OLD).row_id == 3


def test_aliases_and_noise_words():
    from app.facts.matcher import content_words
    assert {"annual", "general", "meeting"} <= content_words("penalty for not holding an AGM")
    assert "not" not in content_words("not in the dataset")


def test_register_enough_when_question_names_the_whole_obligation():
    from app import pipeline
    rows = [{"id": 1, "area": "TDS / Income tax", "compliance": "Advance tax", "form": "Challan",
             "act": "IT Act 1961 / IT Act 2025", "due_rule": "15 Jun, 15 Sep, 15 Dec, 15 Mar"},
            {"id": 2, "area": "Companies Act / ROC", "compliance": "Auditor appointment", "form": "ADT-1",
             "act": "Companies Act 2013", "due_rule": "Within 15 days of the meeting"}]
    for q, rid in [("What are the advance tax due dates?", 1), ("Within how many days must ADT-1 be filed?", 2)]:
        a = answer_question(q, rows, TODAY)
        assert a.row_id == rid and pipeline.register_is_enough(q, a, rows), q


def test_penalty_words_do_not_double_count_the_name():
    rows = [{"id": 1, "area": "TDS / Income tax", "compliance": "Advance tax", "form": "Challan",
             "act": "IT Act 1961 / IT Act 2025", "penalty": "Interest if advance tax paid is less than 90% of the assessed tax"},
            {"id": 2, "area": "TDS / Income tax", "compliance": "Tax audit report", "form": "Form 26",
             "act": "IT Act 1961 / IT Act 2025", "penalty": "Fee Rs 75,000 for a delay up to one month"}]
    assert answer_question("What is the penalty for not getting a tax audit done?", rows, TODAY).row_id == 2


def test_whole_name_beats_a_shared_word():
    rows = [{"id": 1, "area": "TDS / Income tax", "compliance": "TDS deposit", "form": "Challan", "due_rule": "7th"},
            {"id": 2, "area": "Companies Act / ROC", "compliance": "Return of deposits", "form": "DPT-3", "due_rule": "30 June"}]
    assert answer_question("What is the due date for the return of deposits?", rows, TODAY).row_id == 2
    assert answer_question("When must TDS be deposited?", rows, TODAY).row_id == 1


def test_form_code_written_with_the_word_form():
    from app.facts.matcher import question_grams
    assert "msme1" in question_grams("When is MSME Form 1 due?")
    assert "msme1" in question_grams("MSME Form I due date")
    assert "gstr3b" in question_grams("gstr 3b due")


def test_roman_numeral_forms_and_name_fit_tie_break():
    from app.facts.matcher import form_keys
    assert {"formxiii", "formxiv"} <= form_keys("Form XIII / XIV")
    assert form_keys("Form I (registration)") == set()  # stays apart from "MSME Form I"
    rows = [{"id": 1, "area": "GST", "compliance": "Annual return", "form": "GSTR-9", "due_rule": "31 December"},
            {"id": 2, "area": "EPF, ESI and labour", "compliance": "Contract labour – principal employer annual return",
             "form": "Form IX", "due_rule": "By 1 February each year"},
            {"id": 3, "area": "EPF, ESI and labour", "compliance": "Contract labour – contractor half-yearly return",
             "form": "Form XIX", "due_rule": "By 30 January and 30 July"}]
    assert answer_question("principal employer annual return due date", rows, TODAY).row_id == 2
    assert answer_question("Form XIX due date", rows, TODAY).row_id == 3


def test_1961_act_text_is_out_but_its_period_is_still_known():
    from app import pipeline
    from app.laws.catalog import IT_OLD, included
    assert "Income Tax Act 1961.pdf" not in {d.file for d in included()}
    assert pipeline.named_regime("TDS late fee under the Income Tax Act 1961") == IT_OLD


def test_tds_return_means_the_quarterly_statement():
    rows = [{"id": 18, "area": "TDS / Income tax", "compliance": "TDS deposit – non-government deductors", "form": "Challan",
             "due_rule": "7th of next month"},
            {"id": 23, "area": "TDS / Income tax", "compliance": "Quarterly TDS statement", "form": "24Q / 26Q / 27Q",
             "due_rule": "31 Jul, 31 Oct, 31 Jan, 31 May"}]
    assert answer_question("TDS return late fee", rows, TODAY).row_id == 23


def test_paying_matches_payment():
    rows = [{"id": 65, "area": "EPF, ESI and labour", "compliance": "Gratuity – fixed-term employees", "form": "—",
             "penalty": "s.133(g)"},
            {"id": 74, "area": "EPF, ESI and labour", "compliance": "Gratuity payment", "form": "Form V",
             "due_rule": "Pay within 30 days", "penalty": "s.133(g)"}]
    assert answer_question("What is the penalty for not paying gratuity?", rows, TODAY).row_id == 74


def test_rate_row_shows_rate_not_due():
    from app.facts.answer import render

    row = {"compliance": "TDS rate – rent", "form": "194-I", "act": "Income-tax Act, 1961 / 2025",
           "due_rule": "Rate: 2% for plant; 10% for land or building. Threshold: over Rs 50,000 a month"}
    lines = render(row, TODAY).splitlines()
    assert lines[1].startswith("Rate: 2% for plant") and not any(l.startswith("Due:") for l in lines)


def test_brokerage_counts_as_commission():
    from app.facts.matcher import content_words

    assert "commission" in content_words("TDS on brokerage")


def test_llp_word_in_form_column_still_counts():
    from app.facts.matcher import name_words

    row = {"compliance": "LLP annual return", "form": "Form 11 (LLP)"}
    assert name_words(row) == {"llp", "annual"}
    assert "3b" not in name_words({"compliance": "GSTR-3B daily late fee", "form": "GSTR-3B"})
