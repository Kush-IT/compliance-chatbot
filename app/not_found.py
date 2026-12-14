"""The reply when no checked source answers the question: say so plainly, explain why the bot does not guess,
and point to the official place to check for the topic asked about."""
import re

from app.laws.index import AREA_HINTS
from app.regime import named_state

COVERED_STATES = {"Maharashtra", "Gujarat"}
CITY_STATE = {"Mumbai": "Maharashtra", "Pune": "Maharashtra", "Ahmedabad": "Gujarat", "Bengaluru": "Karnataka",
              "Bangalore": "Karnataka", "Chennai": "Tamil Nadu", "Kolkata": "West Bengal", "Hyderabad": "Telangana"}
WHERE = {
    "GST": "CBIC notifications and circulars (cbic-gst.gov.in) and the GST portal (gst.gov.in)",
    "Income tax": "the Income Tax Department (incometaxindia.gov.in) for the Act, Rules, notifications and circulars",
    "Companies": "the Ministry of Corporate Affairs (mca.gov.in) for the Act, Rules and General Circulars",
    "Labour": "EPFO (epfindia.gov.in), ESIC (esic.gov.in) and the Ministry of Labour and Employment (labour.gov.in)",
}
DEFAULT_WHERE = "the website of the ministry or department that administers the law"
ADVISER = "your chartered accountant, company secretary or compliance adviser"


def areas(question: str) -> list[str]:
    return [a for a, rx in AREA_HINTS.items() if re.search(rx, question.lower())]


def not_found_reply(question: str) -> str:
    state = named_state(question)
    state = CITY_STATE.get(state, state)
    if state and state not in COVERED_STATES:
        reason = (f"I cover Central laws and the State laws of Maharashtra and Gujarat. "
                  f"{state} rules are not in my sources, so I can't answer this reliably.")
        where = [f"the {state} government department that administers this law (for example, its commercial tax "
                 f"or labour department)"]
    else:
        reason = ("None of the documents or register entries I work from covers this point, "
                  "and I don't guess, to avoid giving you inaccurate information.")
        where = [WHERE[a] for a in areas(question)] or [DEFAULT_WHERE]
    lines = ["I don't have a verified answer to this question.", "", reason, "", "Where to check:"]
    lines += [f"• {w[0].upper() + w[1:]}" for w in where]
    lines += [f"• Or confirm with {ADVISER}.", "",
              "Tip: naming the form, section or period (for example, \"GSTR-3B for FY 2025-26\") helps me find "
              "the right source."]
    return "\n".join(lines)
