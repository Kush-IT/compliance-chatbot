"""S7-3: acceptance test for the compliance expert (CA/CS) before v1.0.

Runs every approved Q&A pair through the full bot (register, documents, laws, saved official pages, the same
checks as the chat page) and writes a workbook for the expert to judge and sign:

  Sign-off   how to judge, the release gates, and the sign-off cells
  Answers    one row per question: expected answer, the bot's answer and sources, time; the expert's verdict
  Summary    formulas: answer accuracy (gate 95%), refusal accuracy (gate 100%), share answered within 30 s

  python scripts/acceptance.py                 all questions (about 15-40 minutes on this laptop)
  python scripts/acceptance.py --ids 1,5,60    a few questions, to try the workbook

Output: data/acceptance/acceptance-<date>.xlsx
"""
import argparse
import json
import re
import sys
import time
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from openpyxl import Workbook  # noqa: E402
from openpyxl.comments import Comment  # noqa: E402
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side  # noqa: E402
from openpyxl.worksheet.datavalidation import DataValidation  # noqa: E402

QA = REPO / "data" / "knowledge" / "Compliance Dataset Final" / "qa_pairs.jsonl"
OUT = REPO / "data" / "acceptance"
VERDICTS = ["Correct", "Partly correct", "Wrong", "Correct refusal", "Wrong refusal"]
GATE_SOURCE = "Release gates from the design doc, repeated in the agile plan: 95% answer accuracy, 100% refusal accuracy."
SPEED_SOURCE = "Sprint 7 story S7-1: answer within 30 s on the laptop."
NUM = re.compile(r"\d+(?:[.,]\d+)*")

FONT = Font(name="Arial", size=10)
BOLD = Font(name="Arial", size=10, bold=True)
TITLE = Font(name="Arial", size=14, bold=True)
BLUE = Font(name="Arial", size=10, color="0000FF")  # inputs the expert may change
INPUT = PatternFill("solid", start_color="FFFF00")    # cells the expert fills in
HEAD = PatternFill("solid", start_color="D9E1F2")
WRAP = Alignment(wrap_text=True, vertical="top")
THIN = Border(bottom=Side(style="thin", color="BFBFBF"))

# Answers sheet columns
COLS = [("ID", 6), ("Topic", 12), ("Type", 16), ("Question", 40), ("Expected answer (dataset)", 45),
        ("Expected source", 22), ("Bot answer", 55), ("Bot source", 12), ("Sources the bot cited", 40),
        ("Seconds", 9), ("Auto-check: answered or refused as expected", 16), ("Auto-check: key numbers kept", 14),
        ("Expert verdict", 16), ("Expert comment", 40)]
C = {name: chr(ord("A") + i) for i, (name, _) in enumerate(COLS)}


def numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in NUM.findall(text or "")}


def ask_bot(question: str, rows: list[dict]) -> dict:
    """The final event of the chat page's flow. If the bot asks for the period first, pick FY 2025-26 (the
    Income-tax Act, 1961): the Q&A set's income-tax answers were written for that period. Say so in the result."""
    from app import pipeline

    def final_for(q: str) -> dict:
        out = None
        for e in pipeline.ask_stream(q, rows):
            if e and e.get("type") == "final":
                out = e
        return out

    final = final_for(question)
    if final["source"] == "clarify" and "period" in final["answer"]:
        pick = final["options"][0]
        answered = final_for(question.rstrip("?") + pick["append"] + "?")
        answered["answer"] = f"[The bot first asked which period; answered for '{pick['label']}']\n" + answered["answer"]
        return answered
    return final


def run(qa: list[dict], ask_fn, log=print) -> list[dict]:
    results = []
    for q in qa:
        start = time.time()
        f = ask_fn(q["question"])
        secs = round(time.time() - start, 1)
        found = f["source"] not in ("none", "clarify")
        expect = q["answer_type"] == "Answerable"
        want = numbers(q["answer"])
        kept = round(len(want & numbers(f["answer"])) / len(want), 2) if want and found and expect else None
        cited = "; ".join(f"{s.get('title') or s.get('doc')}" + (f" ({s['link']})" if s.get("link") else "")
                          for s in f.get("sources") or [])
        results.append({"ID": q["id"], "Topic": q.get("topic"), "Type": q["answer_type"], "Question": q["question"],
                        "Expected answer (dataset)": q["answer"], "Expected source": q.get("source_document"),
                        "Bot answer": f["answer"], "Bot source": f["source"], "Sources the bot cited": cited,
                        "Seconds": secs, "Auto-check: answered or refused as expected": "Yes" if found == expect else "No",
                        "Auto-check: key numbers kept": kept})
        log(f"#{q['id']:>2} {secs:5.1f}s {f['source']:<9} {q['question'][:70]}")
    return results


def _sheet_answers(wb: Workbook, results: list[dict]):
    ws = wb.create_sheet("Answers")
    for i, (name, width) in enumerate(COLS, 1):
        cell = ws.cell(1, i, name)
        cell.font, cell.fill, cell.alignment = BOLD, HEAD, WRAP
        ws.column_dimensions[chr(ord("A") + i - 1)].width = width
    for r, row in enumerate(results, 2):
        for i, (name, _) in enumerate(COLS, 1):
            cell = ws.cell(r, i, row.get(name))
            cell.font, cell.alignment, cell.border = FONT, WRAP, THIN
        ws[f"{C['Seconds']}{r}"].number_format = "0.0"
        ws[f"{C['Auto-check: key numbers kept']}{r}"].number_format = "0%"
        for name in ("Expert verdict", "Expert comment"):
            ws[f"{C[name]}{r}"].fill = INPUT
    last = max(len(results) + 1, 2)
    dv = DataValidation(type="list", formula1='"' + ",".join(VERDICTS) + '"', allow_blank=True,
                        error="Pick one of the listed verdicts.", errorTitle="Verdict")
    dv.add(f"{C['Expert verdict']}2:{C['Expert verdict']}{last}")
    ws.add_data_validation(dv)
    ws[f"{C['Expert verdict']}1"].comment = Comment(
        "Correct / Partly correct / Wrong for questions the bot answered; Correct refusal / Wrong refusal when it "
        "said it could not find the answer.", "Acceptance test")
    ws.freeze_panes = "E2"
    ws.auto_filter.ref = f"A1:{C['Expert comment']}{last}"
    return last


def _sheet_summary(wb: Workbook, last: int):
    ws = wb.create_sheet("Summary")
    ws.column_dimensions["A"].width = 52
    ws.column_dimensions["B"].width = 18
    ws.column_dimensions["C"].width = 70
    rng = lambda col: f"Answers!${C[col]}$2:${C[col]}${last}"
    typ, ver, sec, auto = rng("Type"), rng("Expert verdict"), rng("Seconds"), rng("Auto-check: answered or refused as expected")
    rows = [
        ("Acceptance summary", None, None, TITLE, None),
        (None, None, None, None, None),
        ("Targets (inputs)", None, None, BOLD, None),
        ("Answer accuracy target", 0.95, GATE_SOURCE, BLUE, "0%"),                                   # B4
        ("Refusal accuracy target", 1.0, GATE_SOURCE, BLUE, "0%"),                                   # B5
        ("Answer time target (seconds)", 30, SPEED_SOURCE, BLUE, "0"),                               # B6
        (None, None, None, None, None),
        ("Questions", None, None, BOLD, None),
        ("Questions in the test", f"=COUNTA({rng('ID')})", None, FONT, "0"),                       # B9
        ("Answerable questions", f'=COUNTIF({typ},"Answerable")', None, FONT, "0"),                  # B10
        ("Not-in-documents questions", f'=COUNTIF({typ},"Not in documents")', None, FONT, "0"),     # B11
        ("Questions judged by the expert", f"=COUNTA({ver})", None, FONT, "0"),                     # B12
        (None, None, None, None, None),
        ("Gate 1: answer accuracy", None, None, BOLD, None),
        ("Answerable questions marked Correct", f'=COUNTIFS({typ},"Answerable",{ver},"Correct")', None, FONT, "0"),  # B15
        ("Answer accuracy", "=IF(B10=0,0,B15/B10)", "Partly correct does not count as correct.", FONT, "0.0%"),       # B16
        ("Gate 1 result", '=IF(B12<B9,"Not all judged",IF(B16>=B4,"PASS","FAIL"))', None, BOLD, None),               # B17
        (None, None, None, None, None),
        ("Gate 2: refusal accuracy (never makes up an answer)", None, None, BOLD, None),
        ("Not-in-documents questions handled correctly",
         f'=COUNTIFS({typ},"Not in documents",{ver},"Correct refusal")+COUNTIFS({typ},"Not in documents",{ver},"Correct")',
         "Counts a correct refusal, or a correct cited answer from a source added after the Q&A set was written "
         "(laws, official pages).", FONT, "0"),                                                                     # B20
        ("Refusal accuracy", "=IF(B11=0,0,B20/B11)", None, FONT, "0.0%"),                                          # B21
        ("Gate 2 result", '=IF(B12<B9,"Not all judged",IF(B21>=B5,"PASS","FAIL"))', None, BOLD, None),            # B22
        (None, None, None, None, None),
        ("Speed (information, not a release gate)", None, None, BOLD, None),
        ("Median answer time (seconds)", f"=IF(COUNT({sec})=0,0,MEDIAN({sec}))", None, FONT, "0.0"),              # B25
        ("Share answered within the time target", f'=IF(COUNT({sec})=0,0,COUNTIF({sec},"<="&B6)/COUNT({sec}))',
         None, FONT, "0%"),                                                                                        # B26
        (None, None, None, None, None),
        ("Before the expert judges", None, None, BOLD, None),
        ("Auto-check: answered or refused as expected", f'=IF(B9=0,0,COUNTIF({auto},"Yes")/B9)',
         "Automatic only: it checks whether the bot answered or refused, not whether the answer is right.", FONT, "0%"),  # B29
        (None, None, None, None, None),
        ("Release decision rule", '=IF(AND(B17="PASS",B22="PASS"),"Both gates met: v1.0 may be accepted",'
                                  '"Gates not met: do not accept yet")', None, BOLD, None),                         # B31
    ]
    for r, (label, value, note, font, fmt) in enumerate(rows, 1):
        if label:
            ws.cell(r, 1, label).font = font if value is None else FONT
        if value is not None:
            cell = ws.cell(r, 2, value)
            cell.font = font
            if fmt:
                cell.number_format = fmt
        if note:
            ws.cell(r, 3, note).font = Font(name="Arial", size=9, italic=True, color="595959")
            ws.cell(r, 3).alignment = WRAP
    ws["A1"].font = TITLE
    return ws


def _sheet_signoff(wb: Workbook, results: list[dict]):
    ws = wb.active
    ws.title = "Sign-off"
    ws.column_dimensions["A"].width = 30
    ws.column_dimensions["B"].width = 90
    lines = [
        ("Compliance chatbot v1.0: acceptance test", None, TITLE),
        (f"Prepared {date.today():%d %b %Y}: {len(results)} questions from the approved Q&A set, answered by the bot "
         "exactly as the chat page answers them.", None, FONT),
        (None, None, None),
        ("How to judge", None, BOLD),
        ("1.", "On the Answers sheet, read the expected answer, the bot's answer and the sources it cited.", FONT),
        ("2.", "Pick a verdict in the yellow 'Expert verdict' column. Answered: Correct / Partly correct / Wrong. "
               "Said it could not find it: Correct refusal / Wrong refusal.", FONT),
        ("3.", "Add a comment for anything Partly correct or Wrong, e.g. which source or date is out of date.", FONT),
        ("4.", "The Summary sheet then shows both release gates. Accept v1.0 only if both say PASS.", FONT),
        (None, None, None),
        ("Cells you fill in", "Yellow cells: 'Expert verdict' and 'Expert comment' on the Answers sheet, and the "
                              "sign-off cells below. Blue numbers on the Summary sheet are targets you may change.", FONT),
        ("Example", "Q: When is GSTR-3B due for a monthly filer? Bot: 'Due on the 20th of the following month [1]' "
                    "-> Expert verdict: Correct; comment: (none). Bot: 'I could not find this' -> Wrong refusal; "
                    "comment: 'Register row #5 has it.'", FONT),
        ("Note", "If the bot first asked for the period, the answer shown is for FY 2025-26 (Income-tax Act, 1961), "
                 "the period the Q&A set was written for; the Bot answer cell says so.", FONT),
        (None, None, None),
        ("Release gates", "='Summary'!B31", BOLD),
        ("Gate 1: answer accuracy", "='Summary'!B17", FONT),
        ("Gate 2: refusal accuracy", "='Summary'!B22", FONT),
        (None, None, None),
        ("Sign-off", None, BOLD),
        ("Name", "", None),
        ("Role (CA / CS)", "", None),
        ("Date", "", None),
        ("Decision", "", None),
        ("Comments / conditions", "", None),
    ]
    for r, (a, b, font) in enumerate(lines, 1):
        if a:
            ws.cell(r, 1, a).font = font if b is None else BOLD if font is None else FONT
        if b is not None:
            cell = ws.cell(r, 2, b)
            cell.font, cell.alignment = (font or FONT), WRAP
            if font is None:
                cell.fill = INPUT
        if a and font is TITLE:
            ws.cell(r, 1).font = TITLE
    decision_row = next(r for r, (a, _, _) in enumerate(lines, 1) if a == "Decision")
    dv = DataValidation(type="list", formula1='"Accept v1.0,Do not accept"', allow_blank=True)
    dv.add(f"B{decision_row}")
    ws.add_data_validation(dv)
    for r, (a, b, _) in enumerate(lines, 1):  # links to the Summary sheet: green
        if isinstance(b, str) and b.startswith("='Summary'"):
            ws.cell(r, 1).font = BOLD
            ws.cell(r, 2).font = Font(name="Arial", size=10, bold=True, color="008000")


def write_workbook(results: list[dict], path: Path) -> Path:
    wb = Workbook()
    _sheet_signoff(wb, results)
    last = _sheet_answers(wb, results)
    _sheet_summary(wb, last)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", help="comma-separated question ids")
    args = ap.parse_args()
    qa = [json.loads(x) for x in QA.read_text(encoding="utf-8").splitlines() if x.strip()]
    if args.ids:
        wanted = {int(x) for x in args.ids.split(",")}
        qa = [q for q in qa if q["id"] in wanted]
    from app.api import register_rows
    from app.speed import warm_up

    warm_up()
    rows = list(register_rows())
    results = run(qa, lambda q: ask_bot(q, rows))
    path = write_workbook(results, OUT / f"acceptance-{date.today().isoformat()}{'-partial' if args.ids else ''}.xlsx")
    print(f"Workbook for the expert: {path}")


if __name__ == "__main__":
    main()
