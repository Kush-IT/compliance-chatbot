import importlib.util
from pathlib import Path

from openpyxl import load_workbook

spec = importlib.util.spec_from_file_location("acceptance", Path(__file__).parents[1] / "scripts" / "acceptance.py")
acceptance = importlib.util.module_from_spec(spec)
spec.loader.exec_module(acceptance)

QA = [{"id": 1, "topic": "GST", "answer_type": "Answerable", "question": "When is GSTR-3B due for a monthly filer?",
       "answer": "On the 20th of the following month.", "source_document": "gst_gstr-3b_2026-12.md"},
      {"id": 2, "topic": "GST", "answer_type": "Answerable", "question": "What is the GSTR-9 late fee?",
       "answer": "Rs 200 a day.", "source_document": "gst_gstr-9_2026-12.md"},
      {"id": 70, "topic": "GST", "answer_type": "Not in documents", "question": "GST rate on phones?",
       "answer": "Not in the documents.", "source_document": ""}]
FINALS = {QA[0]["question"]: {"source": "register", "answer": "Due: 20th of the following month",
                              "sources": [{"title": "Compliance register #5", "link": "https://x"}]},
          QA[1]["question"]: {"source": "none", "answer": "I could not find this.", "sources": []},
          QA[2]["question"]: {"source": "none", "answer": "I could not find this.", "sources": []}}


def test_workbook_has_rows_dropdowns_and_gate_formulas(tmp_path):
    results = acceptance.run(QA, lambda q: FINALS[q], log=lambda m: None)
    assert [r["Auto-check: answered or refused as expected"] for r in results] == ["Yes", "No", "Yes"]
    assert results[0]["Auto-check: key numbers kept"] == 1.0
    path = acceptance.write_workbook(results, tmp_path / "a.xlsx")
    wb = load_workbook(path)
    assert wb.sheetnames == ["Sign-off", "Answers", "Summary"]
    ans = wb["Answers"]
    assert ans["A4"].value == 70 and ans["M2"].fill.start_color.rgb.endswith("FFFF00")
    assert any("Correct refusal" in dv.formula1 for dv in ans.data_validations.dataValidation)
    summ = wb["Summary"]
    assert summ["B16"].value == "=IF(B10=0,0,B15/B10)" and "Answers!$M$2:$M$4" in summ["B12"].value
    assert summ["B4"].value == 0.95 and summ["B5"].value == 1.0
    assert wb["Sign-off"]["B14"].value == "='Summary'!B31"


def test_period_question_is_answered_for_the_current_tax_year():
    calls = []

    def fake_stream(q, rows):
        calls.append(q)
        if len(calls) == 1:
            yield {"type": "final", "source": "clarify", "answer": "Which period is this for?",
                   "options": [{"label": "FY 2025-26 or earlier (1961 Act)", "append": " for FY 2025-26"},
                               {"label": "Tax year 2026-27 onwards (2025 Act)", "append": " for tax year 2026-27"}]}
        else:
            yield {"type": "final", "source": "documents", "answer": "Form 138 [1].", "sources": []}

    from app import pipeline
    orig, pipeline.ask_stream = pipeline.ask_stream, fake_stream
    try:
        f = acceptance.ask_bot("Which form is the quarterly TDS statement on salary?", [])
    finally:
        pipeline.ask_stream = orig
    assert calls[1] == "Which form is the quarterly TDS statement on salary for tax year 2026-27?"
    assert f["answer"].startswith("[The bot first asked which period") and f["source"] == "documents"
