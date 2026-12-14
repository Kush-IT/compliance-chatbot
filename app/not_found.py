"""The reply when no checked source answers the question: say so plainly, explain why the bot does not guess,
and point to the official place to check for the topic asked about."""
import re

from app.laws.index import AREA_HINTS
from app.regime import STATE_TOPICS, named_state

COVERED_STATES = {"Maharashtra", "Gujarat"}
CITY_STATE = {"Mumbai": "Maharashtra", "Pune": "Maharashtra", "Ahmedabad": "Gujarat", "Bengaluru": "Karnataka",
              "Bangalore": "Karnataka", "Chennai": "Tamil Nadu", "Kolkata": "West Bengal", "Hyderabad": "Telangana"}
WHERE = {
    "GST": "CBIC notifications and circulars (cbic-gst.gov.in) and the GST portal (gst.gov.in)",
    "Income tax": "the Income Tax Department (incometaxindia.gov.in) for the Act, Rules, notifications and circulars",
    "Companies": "the Ministry of Corporate Affairs (mca.gov.in) for the Act, Rules and General Circulars",
}
LABOUR_WHERE = [  # the office that runs the scheme the question is about
    (r"\b(pf|epf|epfo|provident fund|edli|pension)\b", "EPFO (epfindia.gov.in) for provident fund rules and circulars"),
    (r"\b(esi|esic)\b", "ESIC (esic.gov.in) for ESI rules and circulars"),
]
LABOUR_DEFAULT = "the Ministry of Labour and Employment (labour.gov.in) for the labour codes and Central Rules"
# Topics a State sets (regime.STATE_TOPICS) -> the State office that notifies them
STATE_OFFICE = [
    (r"minimum\s+wage", "minimum wages", "Labour Department, which notifies the State's minimum wage rates"),
    (r"professional\s+tax", "professional tax", "professional tax (commercial tax) department"),
    (r"shops?\s+(and|&)\s+establishment", "shops and establishments", "Labour Department"),
    (r"labour\s+welfare\s+fund", "labour welfare fund", "Labour Welfare Board"),
    (r"stamp\s+duty", "stamp duty", "Revenue (registration and stamps) department"),
]
DEFAULT_WHERE = "the website of the ministry or department that administers the law"
ADVISER = "your chartered accountant, company secretary or compliance adviser"
TIP = ("Tip: naming the form, section or period (for example, \"GSTR-3B for FY 2025-26\") helps me find "
       "the right source.")


def areas(question: str) -> list[str]:
    return [a for a, rx in AREA_HINTS.items() if re.search(rx, question.lower())]


def _central_where(question: str) -> list[str]:
    q, out = question.lower(), []
    for area in areas(question):
        if area == "Labour":
            out += [w for rx, w in LABOUR_WHERE if re.search(rx, q)] or [LABOUR_DEFAULT]
        else:
            out.append(WHERE[area])
    return out or [DEFAULT_WHERE]


def not_found_reply(question: str) -> str:
    state = CITY_STATE.get(named_state(question) or "", named_state(question))
    topic = next(((name, office) for rx, name, office in STATE_OFFICE if re.search(rx, question, re.I)), None)
    if not topic and STATE_TOPICS.search(question):
        topic = (STATE_TOPICS.search(question).group(0).lower(), "department that administers this law")
    tip = True
    if state and topic:  # a State-set topic: only that State's office can answer it
        name, office = topic
        reason = (f"{name[0].upper() + name[1:]} rules are set by each State, and {state}'s are not in my "
                  f"sources, so I can't give you a reliable answer.")
        where = [f"the {state} Government's {office}"]
        if name == "minimum wages":
            reason += (" If your establishment is in the Central sphere (for example railways, mines, ports or a Central "
                       "Government undertaking), ask for the Central-sphere rates: I have the Labour Bureau rates from "
                       "1 Oct 2026.")
        tip = False
    elif state and state not in COVERED_STATES:
        reason = (f"I cover Central laws and the State laws of Maharashtra and Gujarat. "
                  f"{state} rules are not in my sources, so I can't answer this reliably.")
        where = [f"the {state} government department that administers this law (for example, its commercial tax "
                 f"or labour department)"]
    else:
        reason = ("None of the documents or register entries I work from covers this point, "
                  "and I don't guess, to avoid giving you inaccurate information.")
        where = _central_where(question)
    lines = ["I don't have a verified answer to this question.", "", reason, "", "Where to check:"]
    lines += [f"• {w[0].upper() + w[1:]}" for w in where]
    lines += [f"• Or confirm with {ADVISER}."]
    return "\n".join(lines + (["", TIP] if tip else []))
