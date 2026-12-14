"""What each law PDF in the dataset is: title, area, regime, as-of date and whether it is searched.

Regime and dates come from the documents themselves (title pages, "as on" lines, commencement sections).
Items marked "expert:" in `note` should be confirmed by the compliance expert.
"""
from dataclasses import dataclass

IT_OLD = "Income-tax Act, 1961 regime: tax years / financial years up to 2025-26"
IT_NEW = "Income-tax Act, 2025 regime: from 1 April 2026 (tax year 2026-27 onwards)"
GST = "GST (central)"
LABOUR_CODES = "Labour codes"
LABOUR_OLD = "Pre-labour-code law"
COMPANY = "Companies Act, 2013"


@dataclass(frozen=True)
class LawDoc:
    file: str            # path under the dataset folder
    title: str
    area: str            # GST, Income tax, Labour, Companies
    kind: str            # Act, Rules, Notification, Scheme, Regulations, Guide
    regime: str
    as_of: str           # how current the text is
    link: str | None = None
    jurisdiction: str = "Central"   # or a State name: only searched when the question names that State
    include: bool = True
    note: str = ""
    aliases: tuple = ()  # how people name it in a question, lower case, e.g. ("cgst act",)


CATALOG = [
    # --- Income tax: both regimes are kept; the regime label tells them apart
    LawDoc("Income Tax Act 1961.pdf", "Income-tax Act, 1961", "Income tax", "Act", IT_OLD,
           "consolidated text, date not printed", aliases=("1961 act", "income-tax act, 1961", "income tax act, 1961", "income tax act 1961", "act of 1961"),
           include=False, note="removed 14 Dec 2026: the copy is outdated (no s.234E, old ITR due dates); the register covers FY 2025-26 rules"),
    LawDoc("Income-tax-Rules-1962_2026-04-01_05-44-55_6f86ac_en.pdf", "Income-tax Rules, 1962", "Income tax", "Rules", IT_OLD,
           "downloaded from incometaxindia.gov.in on 1 Apr 2026", aliases=("rules, 1962", "rules 1962", "1962 rules")),
    LawDoc("Income-tax-Act-2025_2026_2026-08-25_10-41-45_a1d3cd_en.pdf", "Income-tax Act, 2025", "Income tax", "Act", IT_NEW,
           "as amended by Finance Act 2026; downloaded 25 Aug 2026", aliases=("2025 act", "income-tax act, 2025", "income tax act, 2025", "income tax act 2025", "new act")),
    LawDoc("Income-tax-Rules-2026_2026-10-23_11-50-47_59f727_en.pdf", "Income-tax Rules, 2026", "Income tax", "Rules", IT_NEW,
           "G.S.R. 198(E) of 20 Mar 2026; downloaded 23 Oct 2026", aliases=("rules, 2026", "rules 2026", "2026 rules")),
    # --- GST
    LawDoc("new-downloads/CGST Act 2017 (India Code, as on 11 Jun 2026).pdf", "Central Goods and Services Tax Act, 2017",
           "GST", "Act", GST, "India Code text as on 11 Jun 2026", aliases=("cgst act", "central goods and services tax act", "gst act")),
    LawDoc("new-downloads/IGST Act 2017 (India Code).pdf", "Integrated Goods and Services Tax Act, 2017", "GST", "Act", GST,
           "India Code text, date not printed", aliases=("igst act", "integrated goods and services tax act")),
    LawDoc("01062021-CGST-Rules-2017-Part-A-Rules.pdf", "CGST Rules, 2017 (Part A: Rules)", "GST", "Rules", GST,
           "consolidated up to 1 Jun 2021: later amendments are missing", note="expert: replace with a current copy", aliases=("cgst rules", "gst rules")),
    LawDoc("new-downloads/CGST Rules 2017 Part B Forms.pdf", "CGST Rules, 2017 (Part B: Forms)", "GST", "Rules", GST,
           "date not printed"),
    LawDoc("new-downloads/CBIC Notification 12-2024-CT (GST Council copy).pdf", "Notification No. 12/2024-Central Tax",
           "GST", "Notification", GST, "10 Jul 2024"),
    LawDoc("new-downloads/CBIC Notification 19-2021-CT.pdf", "Notification No. 19/2021-Central Tax (GSTR-3B late fee)",
           "GST", "Notification", GST, "1 Jun 2021"),
    LawDoc("Compensation_Cess01_2021_rate_eng.pdf", "Compensation Cess (Rate) Notification 01/2021", "GST", "Notification",
           GST, "2021"),
    LawDoc("Compensation_Cess02_2021_rate_eng.pdf", "Compensation Cess (Rate) Notification 02/2021", "GST", "Notification",
           GST, "2021"),
    LawDoc("new-downloads/GSTR-9A functionality note.pdf", "GSTR-9A functionality note (GSTN)", "GST", "Guide", GST, "date not printed"),
    LawDoc("gstr9cofflineutility.pdf", "FAQs and user manual: GSTR-9C offline utility (GSTN)", "GST", "Guide", GST,
           "date not printed"),
    LawDoc("The Gujarat Goods and Services Tax Rules,2017(amended up to 01-01-2022).pdf", "Gujarat GST Rules, 2017", "GST",
           "Rules", "GST (Gujarat)", "amended up to 1 Jan 2022", jurisdiction="Gujarat"),
    LawDoc("THE MAHARASHTRA GOODS AND SERVICES TAX ACT, 2017..pdf", "Maharashtra GST Act, 2017", "GST", "Act",
           "GST (Maharashtra)", "date not printed", jurisdiction="Maharashtra"),
    LawDoc("CGST-Act-Updated-31082021.pdf", "CGST Act, 2017 (updated to 31 Aug 2021)", "GST", "Act", GST, "31 Aug 2021",
           include=False, note="superseded by the India Code copy as on 11 Jun 2026"),
    LawDoc("IGST-bill-e.pdf", "IGST Bill, 2017", "GST", "Bill", GST, "2017", include=False,
           note="a draft Bill, not the law in force; the IGST Act copy is used"),
    # --- Labour codes
    LawDoc("aA2020-36.pdf", "Code on Social Security, 2020", "Labour", "Act", LABOUR_CODES, "as on 21 Nov 2025", aliases=("social security code", "code on social security", "ss code")),
    LawDoc("Code on Wages, 2019.pdf", "Code on Wages, 2019", "Labour", "Act", LABOUR_CODES, "text as enacted, 8 Aug 2019", aliases=("code on wages", "wage code", "wages code")),
    LawDoc("Industrial Relations Code, 2020.pdf", "Industrial Relations Code, 2020", "Labour", "Act", LABOUR_CODES,
           "text as enacted, 28 Sep 2020", aliases=("industrial relations code", "ir code")),
    LawDoc("Occupational Safety, Health and Working Conditions Code, 2020.pdf",
           "Occupational Safety, Health and Working Conditions Code, 2020", "Labour", "Act", LABOUR_CODES,
           "text as enacted, 28 Sep 2020", aliases=("osh code", "occupational safety")),
    LawDoc("new-downloads/Social Security (Central) Rules 2026 - Gazette.pdf", "Code on Social Security (Central) Rules, 2026",
           "Labour", "Rules", LABOUR_CODES, "Gazette, 2026"),
    LawDoc("new-downloads/EPF Scheme 2026 (GSR 525E).pdf", "Employees' Provident Fund Scheme, 2026 (G.S.R. 525(E))",
           "Labour", "Scheme", LABOUR_CODES, "Gazette, 2026"),
    LawDoc("new-downloads/ESI (General) Regulations 2026 - Gazette.pdf", "ESI (General) Regulations, 2026", "Labour",
           "Regulations", LABOUR_CODES, "Gazette, 2026"),
    LawDoc("new-downloads/SO 2698(E) 29 May 2026.pdf", "Notification S.O. 2698(E)", "Labour", "Notification", LABOUR_CODES,
           "29 May 2026"),
    LawDoc("new-downloads/SO 6339(E) ESI wage ceiling 20 Nov 2026.pdf", "Notification S.O. 6339(E): ESI wage ceiling",
           "Labour", "Notification", LABOUR_CODES, "20 Nov 2026"),
    LawDoc("new-downloads/Labour Codes Compliance Handbook 2026.pdf", "Compliance handbook for employers under the four labour codes",
           "Labour", "Guide", LABOUR_CODES, "2026"),
    LawDoc("new-downloads/MoLE OSH FAQ.pdf", "Ministry of Labour FAQ on the OSH Code", "Labour", "Guide", LABOUR_CODES,
           "date not printed"),
    LawDoc("The labour codes are new..pdf", "New labour codes: overview booklet", "Labour", "Guide", LABOUR_CODES,
           "date not printed"),
    LawDoc("new-downloads/SS Code First Schedule (labour.gov.in).pdf", "Code on Social Security, 2020 (labour.gov.in copy)",
           "Labour", "Act", LABOUR_CODES, "text as enacted, 28 Sep 2020", include=False,
           note="duplicate of the newer copy as on 21 Nov 2025 (aA2020-36.pdf)"),
    LawDoc("Code on Social Security, 2020.pdf", "(mislabelled file)", "Labour", "Act", LABOUR_CODES, "",
           include=False, note="file name says Social Security Code but it contains the Industrial Relations Code: duplicate"),
    LawDoc("EPFAct1952.pdf", "Employees' Provident Funds and Miscellaneous Provisions Act, 1952", "Labour", "Act",
           LABOUR_OLD, "date not printed", note="expert: confirm which periods it still governs", aliases=("epf act", "provident funds act")),
    LawDoc("ESI Act, 1948 (text version, to replace your scanned copy).pdf", "Employees' State Insurance Act, 1948", "Labour",
           "Act", LABOUR_OLD, "updated on 8 Aug 2024", note="expert: confirm which periods it still governs", aliases=("esi act", "employees' state insurance act")),
    LawDoc("ESI (Central) Rules, 1950.pdf", "ESI (Central) Rules, 1950", "Labour", "Rules", LABOUR_OLD, "as on 26 Apr 2024"),
    LawDoc("EDLI_Manual.pdf", "Manual of accounting procedure: EDLI Scheme, 1976", "Labour", "Guide", LABOUR_OLD,
           "date not printed"),
    LawDoc("Employees’ State Insurance Act, 1948.pdf", "Employees' State Insurance Act, 1948 (scanned)", "Labour", "Act",
           LABOUR_OLD, "", include=False, note="scanned copy; the text version is used"),
    # --- Companies
    LawDoc("CompaniesAct2013.pdf", "Companies Act, 2013", "Companies", "Act", COMPANY, "date not printed",
           link="https://www.mca.gov.in/Ministry/pdf/CompaniesAct2013.pdf", aliases=("companies act",)),
    LawDoc("Companies (Accounts) Rules, 2014.pdf", "Companies (Accounts) Rules, 2014", "Companies", "Rules", COMPANY,
           "Gazette of 31 Mar 2014 (original notification)"),
    LawDoc("new-downloads/GSR 943(E) Directors Amendment Rules 2025.pdf", "Companies (Appointment and Qualification of "
           "Directors) Amendment Rules, 2025 (G.S.R. 943(E))", "Companies", "Rules", COMPANY, "2025"),
]


def included() -> list[LawDoc]:
    return [d for d in CATALOG if d.include]
