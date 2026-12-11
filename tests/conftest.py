from datetime import date

import pytest

from app.facts.db import get_engine
from app.facts.importer import import_register


def _row(id, compliance, form=None, area="GST", frequency=None, due=None, relief=None,
         relief_ends=None, valid_until=None, penalty=None, status="In dataset", act="CGST Act 2017"):
    return {
        "id": id, "area": area, "compliance": compliance, "form": form, "act": act,
        "applicability": None, "jurisdiction": "All India", "frequency": frequency, "due_rule": due,
        "relief": relief, "circular": None, "effective_from": None, "valid_until": None,
        "penalty": penalty, "law_section": "s.1", "status": status, "official_link": f"https://example.gov.in/{id}",
        "source": None, "relief_ends_on": relief_ends, "valid_until_date": valid_until,
    }


@pytest.fixture
def rows():
    """A small register that mirrors real rows."""
    return [
        _row(6, "Summary return and tax payment (monthly)", "GSTR-3B", frequency="Monthly",
             due="20th of the following month", penalty="Max late fee: Rs 5,000"),
        _row(7, "Summary return and tax payment (QRMP)", "GSTR-3B", frequency="Quarterly",
             due="22nd or 24th of the month after the quarter"),
        _row(8, "GSTR-3B daily late fee; cap above Rs 5 cr", "GSTR-3B", penalty="Rs 50 per day"),
        _row(23, "Quarterly TDS statement", "24Q / 26Q / 27Q", area="TDS / Income tax", frequency="Quarterly",
             due="31 Jul, 31 Oct, 31 Jan, 31 May", valid_until=date(2026, 5, 31), act="IT Act 1961"),
        _row(24, "Quarterly TDS statement", "Form 138 (salary) / 140 (residents)", area="TDS / Income tax",
             frequency="Quarterly", due="31 Jul, 31 Oct, 31 Jan, 31 May", act="IT Act 2025"),
        _row(36, "Financial statements", "AOC-4, AOC-4 CFS, XBRL", area="Companies Act / ROC",
             due="Within 30 days of the AGM (permanent rule)",
             relief="FY 2025-26 ONLY: no additional fees up to 31 Dec 2026", relief_ends=date(2026, 12, 31)),
        _row(41, "Director KYC", "DIR-3 KYC", area="Companies Act / ROC", due="Not in dataset",
             status="Not in dataset – collect"),
        _row(67, "Professional tax", "State form", area="EPF, ESI and labour", due="Not in dataset",
             status="Not in dataset – collect"),
    ]


@pytest.fixture
def engine(tmp_path):
    return get_engine(f"sqlite:///{(tmp_path / 'facts.db').as_posix()}")


@pytest.fixture
def register_xlsx(tmp_path):
    import openpyxl
    from app.facts.importer import HEADERS

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Register"
    ws.append(list(HEADERS))
    blank = ["—"] * (len(HEADERS) - 3)
    ws.append([1, "GST", "GST registration", *blank])
    r = [2, "Companies Act / ROC", "Financial statements", *blank]
    r[12] = "Relief ends 31 Dec 2026"
    ws.append(r)
    r = [3, "TDS / Income tax", "TDS deposit", *blank]
    r[12] = "31 Mar 2026 (deductions)"
    ws.append(r)
    r = [4, "EPF, ESI and labour", "EPF damages", *blank]
    r[12] = "Current scheme; also applies from 14 Jun 2024"
    ws.append(r)
    path = tmp_path / "register.xlsx"
    wb.save(path)
    return path


@pytest.fixture
def imported(engine, register_xlsx):
    import_register(register_xlsx, engine)
    return engine


@pytest.fixture(autouse=True)
def no_live_web(monkeypatch, request):
    """Tests never touch the crawled pages, Brave or Ollama unless a test asks for it."""
    from app import pipeline, speed

    speed.forget_all()  # no saved answers from another test
    from app import api
    log_dir = request.getfixturevalue("tmp_path") / "logs"
    monkeypatch.setattr(api, "log_question", lambda *a, **k: speed.log_question(*a, **k, folder=log_dir))

    if "real_web_switch" not in request.keywords:
        monkeypatch.setattr(pipeline, "web_enabled", lambda: False)
        monkeypatch.setattr(pipeline, "live_search_enabled", lambda: False)
        monkeypatch.setattr(pipeline, "laws_enabled", lambda: False)
