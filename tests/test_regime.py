from datetime import date

from app.laws.catalog import IT_NEW, IT_OLD
from app.regime import detect_period, period_question, state_question

TODAY = date(2026, 12, 11)


def test_transition_rule_fy_ay_tax_year():
    # S5 demo: the same question for FY 2025-26 and tax year 2026-27 gets different Acts
    assert detect_period("TDS return due date for FY 2025-26").regime == IT_OLD
    assert detect_period("TDS return due date for tax year 2026-27").regime == IT_NEW
    assert detect_period("ITR for AY 2026-27").regime == IT_OLD        # AY 2026-27 = FY 2025-26
    assert detect_period("ITR for AY 2027-28").regime == IT_NEW
    assert detect_period("for F.Y. 2024-25").regime == IT_OLD
    assert detect_period("FY 2026-27 advance tax").regime == IT_NEW


def test_months_and_relative_years():
    assert detect_period("TDS on rent paid in March 2026").regime == IT_OLD
    assert detect_period("TDS on rent paid on 5 April 2026").regime == IT_NEW
    assert detect_period("TDS deposit for this year", TODAY).fy_start == 2026
    assert detect_period("ITR for last financial year", TODAY).fy_start == 2025


def test_labels():
    assert detect_period("FY 2025-26").label == "FY 2025-26 (AY 2026-27)"
    assert detect_period("tax year 2026-27").label == "tax year 2026-27"
    assert "Income-tax Act, 1961" in detect_period("AY 2026-27").note()


def test_bad_year_pairs_are_ignored():
    assert detect_period("FY 2025-27") is None


def test_ask_for_period_only_when_it_matters():
    assert period_question("When is the TDS return due?")                      # income tax, no period
    assert "financial year or an assessment year" in period_question("What is the ITR due date for 2026-27?")["text"]
    assert period_question("When is the TDS return due for FY 2025-26?") is None  # period given
    assert period_question("Which Act applies from April 2026?") is None          # about the transition itself
    assert period_question("When is GSTR-3B due?") is None                         # not income tax
    assert period_question("Under the 1961 Act, who must file a return?") is None  # Act named


def test_ask_for_state():
    q = state_question("What is the professional tax rate?")
    assert q and "State" in q["text"] and q["options"][0]["append"] == " in Maharashtra"
    assert state_question("What is the professional tax rate in Karnataka?") is None
    assert state_question("When is GSTR-3B due?") is None
