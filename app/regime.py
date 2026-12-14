"""S5-2 / S5-3: which Income-tax Act applies to the period a question is about, and when to ask first.

The rule is the dataset's own (register #17, IT Act 2025 s.536): FY 2025-26 and earlier, including corrections
for those years, stay under the Income-tax Act, 1961 and Rules, 1962; tax year 2026-27 onward is under the
Income-tax Act, 2025 and Rules, 2026. Assessment year 2026-27 is FY 2025-26.
"""
import re
from dataclasses import dataclass
from datetime import date

from app.laws.catalog import IT_NEW, IT_OLD

FIRST_NEW_YEAR = 2026  # tax year 2026-27 is the first under the 2025 Act
MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
_YR = r"(20\d{2})\s*[-–/]\s*(\d{2,4})"
AY_RE = re.compile(r"\b(?:a\.?\s?y\.?|assessment\s+year)\s*" + _YR, re.I)
FY_RE = re.compile(r"\b(?:f\.?\s?y\.?|financial\s+year|previous\s+year|tax\s+year|t\.?\s?y\.?)\s*" + _YR, re.I)
BARE_RE = re.compile(r"\b" + _YR + r"\b")
MONTH_RE = re.compile(r"\b(\d{1,2}\s+)?(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?,?\s+(20\d{2})\b", re.I)
THIS_YEAR = re.compile(r"\b(this|current)\s+(financial\s+|tax\s+)?year\b", re.I)
LAST_YEAR = re.compile(r"\b(last|previous)\s+(financial|tax)\s+year\b|\blast\s+year\b", re.I)

INCOME_TAX = re.compile(r"\b(income[-\s]?tax|itr|tds|tcs|tax\s+year|assessment\s+year|form\s*(16|24q|26q|27q|26as|138|140)"
                        r"|advance\s+tax|tax\s+audit|return\s+of\s+income|tax\s+deducted|deductor|assessee|cbdt)\b", re.I)
# Questions whose answer differs between the Acts (forms, sections, returns, fees, rates, due dates).
DIFFERS = re.compile(r"\b(forms?|sections?|rules?|returns?|itr|fees?|penalt(y|ies)|rates?|slabs?|deductions?|due|deadline"
                     r"|deposit(ed)?|deduct(ed)?"
                     r"|last\s+date|fil(e|ing)|audit|statements?|interest|limit|threshold)\b", re.I)
ABOUT_TRANSITION = re.compile(r"\b(which\s+act|transition|new\s+act|old\s+act|1961|2025\s+act|act,?\s+2025|s\.?\s*536"
                              r"|replace[sd]?|come\s+into\s+force)\b", re.I)

STATES = ["Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh", "Goa", "Gujarat", "Haryana",
          "Himachal Pradesh", "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh", "Maharashtra", "Manipur",
          "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana",
          "Tripura", "Uttar Pradesh", "Uttarakhand", "West Bengal", "Delhi", "Jammu and Kashmir", "Ladakh",
          "Puducherry", "Chandigarh", "Andaman and Nicobar", "Lakshadweep", "Dadra and Nagar Haveli", "Daman and Diu",
          "Mumbai", "Bengaluru", "Bangalore", "Chennai", "Kolkata", "Hyderabad", "Pune", "Ahmedabad",
          "Noida", "Ghaziabad", "Lucknow", "Kanpur", "Gurugram", "Gurgaon", "Faridabad", "Patna", "Shillong", "Indore",
          "Bhopal", "Dehradun", "Haridwar", "Ludhiana", "Amritsar", "Mohali", "Mysuru", "Mysore", "Port Blair",
          "Sri Vijaya Puram", "Coimbatore", "Madurai"]
# States and UTs whose own minimum wage notifications are in the sources (app/data/state_wages.json, plus Gujarat)
WAGE_STATES = {"Gujarat", "Andaman and Nicobar", "Bihar", "Delhi", "Haryana", "Karnataka", "Madhya Pradesh",
               "Meghalaya", "Punjab", "Tamil Nadu", "Uttar Pradesh", "Uttarakhand"}
STATE_RATES = re.compile(r"\bstate\s+rates?\b", re.I)
CITY_STATE = {"Mumbai": "Maharashtra", "Pune": "Maharashtra", "Ahmedabad": "Gujarat", "Bengaluru": "Karnataka",
              "Bangalore": "Karnataka", "Chennai": "Tamil Nadu", "Kolkata": "West Bengal", "Hyderabad": "Telangana",
              "Noida": "Uttar Pradesh", "Ghaziabad": "Uttar Pradesh", "Lucknow": "Uttar Pradesh", "Kanpur": "Uttar Pradesh",
              "Gurugram": "Haryana", "Gurgaon": "Haryana", "Faridabad": "Haryana", "Patna": "Bihar", "Shillong": "Meghalaya",
              "Indore": "Madhya Pradesh", "Bhopal": "Madhya Pradesh", "Dehradun": "Uttarakhand", "Haridwar": "Uttarakhand",
              "Ludhiana": "Punjab", "Amritsar": "Punjab", "Mohali": "Punjab", "Mysuru": "Karnataka", "Mysore": "Karnataka",
              "Port Blair": "Andaman and Nicobar", "Sri Vijaya Puram": "Andaman and Nicobar", "Coimbatore": "Tamil Nadu",
              "Madurai": "Tamil Nadu"}
CENTRAL_SPHERE = re.compile(r"\b(central\s+(sphere|government\s+rates?)|central\s+minimum|vda)\b", re.I)
STATE_TOPICS = re.compile(r"\b(professional\s+tax|minimum\s+wages?|shops?\s+(and|&)\s+establishments?"
                          r"|labour\s+welfare\s+fund|stamp\s+duty|state\s+holidays?|leave\s+rules)\b", re.I)


@dataclass(frozen=True)
class Period:
    fy_start: int   # 2025 for FY 2025-26 / AY 2026-27 / tax year 2025-26
    said: str       # the words in the question, e.g. "AY 2026-27"

    @property
    def regime(self) -> str:
        return IT_NEW if self.fy_start >= FIRST_NEW_YEAR else IT_OLD

    @property
    def act(self) -> str:
        return ("Income-tax Act, 2025 and Income-tax Rules, 2026" if self.fy_start >= FIRST_NEW_YEAR
                else "Income-tax Act, 1961 and Income-tax Rules, 1962")

    @property
    def label(self) -> str:
        y = f"{self.fy_start}-{(self.fy_start + 1) % 100:02d}"
        return f"tax year {y}" if self.fy_start >= FIRST_NEW_YEAR else f"FY {y} (AY {self.fy_start + 1}-{(self.fy_start + 2) % 100:02d})"

    def note(self) -> str:
        """Told to the model and shown with the answer."""
        return (f"The question is about {self.label} ({self.said}), so only the {self.act} apply. "
                f"Give only that Act's forms, sections and rules.")


def _fy_from_month(month: str, year: int) -> int:
    return year if MONTHS[month[:3].lower()] >= 4 else year - 1


def _end_ok(start: int, end: str) -> bool:
    return int(end) % 100 == (start + 1) % 100


def fy_today(today: date | None = None) -> int:
    today = today or date.today()
    return today.year if today.month >= 4 else today.year - 1


def detect_period(question: str, today: date | None = None) -> Period | None:
    if m := AY_RE.search(question):
        if _end_ok(int(m.group(1)), m.group(2)):
            return Period(int(m.group(1)) - 1, m.group(0).strip())
    if m := FY_RE.search(question):
        if _end_ok(int(m.group(1)), m.group(2)):
            return Period(int(m.group(1)), m.group(0).strip())
    if m := MONTH_RE.search(question):
        return Period(_fy_from_month(m.group(2), int(m.group(3))), m.group(0).strip())
    if m := THIS_YEAR.search(question):
        return Period(fy_today(today), m.group(0))
    if m := LAST_YEAR.search(question):
        return Period(fy_today(today) - 1, m.group(0))
    return None


def is_income_tax(question: str) -> bool:
    return bool(INCOME_TAX.search(question))


def period_question(question: str) -> dict | None:
    """S5-3: an income-tax question whose answer depends on the Act, with no period and no Act named -> ask."""
    if not is_income_tax(question) or detect_period(question) or ABOUT_TRANSITION.search(question):
        return None
    if not DIFFERS.search(question):
        return None
    bare = BARE_RE.search(question)
    why = (f'"{bare.group(0)}" could be a financial year or an assessment year, and the two Income-tax Acts differ. '
           if bare else "The Income-tax Act, 1961 and the Income-tax Act, 2025 have different forms and sections. ")
    return {"text": why + "Which period is this for?",
            "options": [{"label": "FY 2025-26 or earlier (1961 Act)", "append": " for FY 2025-26"},
                        {"label": "Tax year 2026-27 onwards (2025 Act)", "append": " for tax year 2026-27"}]}


def named_state(question: str) -> str | None:
    q = question.lower()
    return next((s for s in STATES if re.search(r"\b" + re.escape(s.lower()) + r"\b", q)), None)


def state_rates_missing(question: str) -> bool:
    """A State's own minimum wage rates were asked for, and that State's circulars are not in the sources."""
    if not (re.search(r"minimum\s+wage", question, re.I) and STATE_RATES.search(question)):
        return False
    place = named_state(question)
    return CITY_STATE.get(place, place) not in WAGE_STATES


def missing_wage_state(question: str) -> str:
    """The State named in a minimum wage question (a city gives its State), for the reply's wording."""
    place = named_state(question)
    return CITY_STATE.get(place, place) or "This State"


def state_question(question: str) -> dict | None:
    """S5-3: a topic that differs by State, with no State named -> ask."""
    m = STATE_TOPICS.search(question)
    if not m or CENTRAL_SPHERE.search(question) or STATE_RATES.search(question):
        return None
    place = named_state(question)
    if re.match(r"minimum\s+wage", m.group(0), re.I):  # the Centre also sets minimum wages, for its own sphere
        state = CITY_STATE.get(place, place)
        states = [state] if state else ["Maharashtra", "Gujarat", "Karnataka", "Tamil Nadu", "Delhi"]
        options = [{"label": "Central sphere", "append": " (Central sphere)"}] + \
                  [{"label": f"{s} State rates", "append": f" ({s} State rates)" if place else f" in {s} (State rates)"}
                   for s in states]
        return {"text": "Minimum wages are set by the Central Government for its sphere (for example railways, mines, "
                        "ports and Central undertakings) and by each State for the rest. Which applies?",
                "options": options, "free_text": True}
    if place:
        return None
    options = [{"label": s, "append": f" in {s}"} for s in ("Maharashtra", "Gujarat", "Karnataka", "Tamil Nadu", "Delhi")]
    return {"text": f"{m.group(0)[0].upper() + m.group(0)[1:]} differs from State to State. Which State is this for?",
            "options": options, "free_text": True}
