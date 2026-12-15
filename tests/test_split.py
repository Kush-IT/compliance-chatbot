import pytest

from app import pipeline
from app.rag.answer import RagAnswer
from app.split import combine, split_question


@pytest.mark.parametrize("question,parts", [
    ("When is GSTR-3B due and when is AOC-4 due?", ["When is GSTR-3B due?", "When is AOC-4 due?"]),
    ("When are GSTR-3B and AOC-4 due?", ["When are GSTR-3B due?", "When are AOC-4 due?"]),
    ("gstr 3b and aoc 4 due date", ["gstr 3b due date?", "aoc 4 due date?"]),
    ("When is GSTR-3B due? What about AOC-4?", ["When is GSTR-3B due?", "When is AOC-4 due?"]),
    ("When is GSTR-3B due and AOC-4?", ["When is GSTR-3B due?", "When is AOC-4 due?"]),
    ("What is the TDS rate on rent and on professional fees?",
     ["What is the TDS rate on rent?", "What is the TDS rate on professional fees?"]),
    ("What is blocked ITC under GST and what is the time limit to claim ITC?",
     ["What is blocked ITC under GST?", "what is the time limit to claim ITC?"]),
])
def test_splits(rows, question, parts):
    assert split_question(question, rows) == parts


@pytest.mark.parametrize("question", [
    "What is the due date and late fee of GSTR-3B?",      # one row answers both
    "When is GSTR-3B due and what is its late fee?",      # "its" needs the first half
    "What is the difference between GSTR-2A and GSTR-2B?",
    "Should AOC-4 or MGT-7 be filed first?",
    "Does an LLP with turnover of 30 lakh and contribution of 20 lakh need an audit?",
    "When is GSTR-3B due?",
])
def test_stays_whole(rows, question):
    assert split_question(question, rows) == [question]


def test_combine_renumbers_sources():
    finals = [
        {"source": "register", "answer": "GSTR-3B: 20th", "sources": [{"n": 1, "title": "Register #6"}]},
        {"source": "documents", "answer": "Rule [1] and [2].", "sources": [{"n": 1, "title": "A"}, {"n": 2, "title": "B"}]},
    ]
    f = combine(["Q1?", "Q2?"], finals)
    assert f["source"] == "documents"
    assert f["answer"] == "1. Q1?\nGSTR-3B: 20th\n\n2. Q2?\nRule [2] and [3]."
    assert [s["n"] for s in f["sources"]] == [1, 2, 3] and f["sources"][2]["title"] == "B"


def test_two_register_questions_answered_together(rows):
    def boom(q):
        raise AssertionError("documents should not be searched")
    r = pipeline.ask("When is GSTR-3B due and when is AOC-4 due?", rows, rag_answer=boom)
    assert r.source == "register"
    assert "1. When is GSTR-3B due?" in r.text and "20th of the following month" in r.text
    assert "2. When is AOC-4 due?" in r.text and "Within 30 days of the AGM" in r.text
    assert [p["source"] for p in r.detail["parts"]] == ["register", "register"]


def test_mixed_parts_list_all_sources(rows):
    docs = lambda q: RagAnswer(True, "Blocked ITC rule [1].", [{"n": 1, "doc": "d", "title": "T", "link": "https://x",
                                                                 "date": "d"}])
    r = pipeline.ask("When is GSTR-3B due? What is blocked ITC under GST?", rows, rag_answer=docs)
    assert r.source == "documents"
    assert "Blocked ITC rule [2]." in r.text and "[2] T: https://x (d)" in r.text
