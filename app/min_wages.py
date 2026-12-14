"""Central sphere minimum wages (Labour Bureau VDA order 6/1/2026-VDA, 30 Sep 2026, from 1 Oct 2026).

The small model mixed up the two look-ups (city -> area, then area -> rate) and quoted the Area A rate for Surat, so
these questions are answered from this table instead. Figures are the basic rate + VDA per day, as in the order;
the same order is in the knowledge files (minwages_central-vda_2026-10.md) for anything this table does not cover.
"""
import re

DOC = "minwages_central-vda_2026-10.md"
SOURCE = {"n": 1, "doc": DOC,
          "title": "Labour Bureau order on VDA for Central sphere minimum wages, File No. 6/1/2026-VDA",
          "link": "sources/Labour Bureau VDA order 30 Sep 2026 (VDA-Oct-26).pdf",
          "date": "30 September 2026; rates apply from 1 October 2026",
          "as_of": "30 September 2026", "reviewed": False}
EFFECTIVE = "1 Oct 2026"

AREA_A = ["Ahmedabad", "Hyderabad", "Faridabad", "Bengaluru", "Bangalore", "Kanpur", "Ghaziabad", "Delhi", "New Delhi",
          "Chennai", "Noida", "Mumbai", "Greater Mumbai", "Nagpur", "Secunderabad", "Kolkata", "Lucknow", "Gurgaon",
          "Gurugram", "Navi Mumbai", "Pune"]
AREA_B = ["Agra", "Gwalior", "Port Blair", "Ajmer", "Hubli", "Dharwad", "Puducherry", "Pondicherry", "Aligarh", "Indore",
          "Raipur", "Allahabad", "Prayagraj", "Jabalpur", "Rourkela", "Amravati", "Jaipur", "Rajkot", "Amritsar",
          "Jalandhar", "Ranchi", "Asansol", "Saharanpur", "Aurangabad", "Jammu", "Salem", "Bareilly", "Jamnagar", "Sangli",
          "Belgaum", "Belagavi", "Jamshedpur", "Shillong", "Bhavnagar", "Jhansi", "Siliguri", "Bhiwandi", "Jodhpur",
          "Solapur", "Bhopal", "Kannur", "Srinagar", "Bhubaneswar", "Kochi", "Cochin", "Surat", "Bikaner", "Kolhapur",
          "Thiruvananthapuram", "Trivandrum", "Bokaro", "Kollam", "Thrissur", "Chandigarh", "Kota", "Tiruchirappalli",
          "Trichy", "Coimbatore", "Kozhikode", "Calicut", "Tiruppur", "Cuttack", "Ludhiana", "Ujjain", "Dehradun",
          "Madurai", "Vadodara", "Baroda", "Dhanbad", "Malappuram", "Varanasi", "Durgapur", "Malegaon", "Vasai", "Virar",
          "Bhilai", "Durg", "Mangalore", "Mangaluru", "Vijayawada", "Erode", "Meerut", "Visakhapatnam", "Vizag",
          "Firozabad", "Moradabad", "Warangal", "Goa", "Mysore", "Mysuru", "Gorakhpur", "Nanded", "Nashik", "Gulbarga",
          "Kalaburagi", "Nellore", "Guntur", "Panchkula", "Guwahati", "Patna"]

SKILLS = ["Unskilled", "Semi-skilled or unskilled supervisory", "Skilled or clerical", "Highly skilled"]
# employment -> {area: [(basic, vda) for each of SKILLS]}; areas "A", "B", "C" (mines: "above", "below" ground)
RATES = {
    "Agriculture": {"A": [(333, 204), (364, 223), (395, 242), (438, 267)],
                    "B": [(303, 188), (335, 204), (364, 223), (407, 248)],
                    "C": [(300, 186), (307, 189), (334, 204), (364, 223)]},
    "Construction (roads, runways, buildings, cabling, electric, water and sewer lines)":
                   {"A": [(523, 317), (579, 354), (637, 387), (693, 418)],
                    "B": [(437, 267), (494, 300), (579, 354), (637, 387)],
                    "C": [(350, 215), (410, 251), (494, 300), (579, 354)]},
    "Mines (gypsum, bauxite, manganese, copper, clay, stone and similar)":
                   {"above": [(350, 215), (437, 267), (523, 317), (610, 369)],
                    "below": [(437, 267), (523, 317), (610, 369), (683, 412)]},
}
FLAT = {  # one rate for every worker category
    "Sweeping and cleaning": {"A": (523, 317), "B": (437, 267), "C": (350, 215)},
    "Loading and unloading (railway goods sheds, godowns, warehouses, docks, ports, airports)":
        {"A": (523, 317), "B": (437, 267), "C": (350, 215)},
    "Watch and ward without arms": {"A": (637, 387), "B": (579, 354), "C": (494, 300)},
    "Watch and ward with arms": {"A": (693, 418), "B": (637, 387), "C": (579, 354)},
}
EMPLOYMENT_WORDS = [
    (r"\bwatch\s*(and|&)\s*ward\b.*\bwith(out)?\s+arms?\b|\b(armed|unarmed)\b|\bsecurity\b|\bguards?\b", None),
    (r"\bagricultur\w*|\bfarm\w*", "Agriculture"),
    (r"\bconstruction\b|\bbuilding\b|\broads?\b|\brunways?\b|\bcabling\b", next(k for k in RATES if k.startswith("Construction"))),
    (r"\bmines?\b|\bmining\b|\bquarr\w*", next(k for k in RATES if k.startswith("Mines"))),
    (r"\bsweep\w*|\bcleaning\b|\bcleaners?\b|\bhousekeeping\b", "Sweeping and cleaning"),
    (r"\bloading\b|\bunloading\b|\bporters?\b|\bwarehous\w*|\bgodowns?\b", next(k for k in FLAT if k.startswith("Loading"))),
]
SKILL_WORDS = [(r"\bhighly[\s-]+skilled\b", 3), (r"\bsemi[\s-]*skilled\b|\bsupervisory\b", 1),
               (r"\bunskilled\b", 0), (r"\bskilled\b|\bclerical\b|\bclerks?\b", 2)]
ASKS = re.compile(r"\bminimum\s+wages?\b|\bvda\b|\bvariable\s+dearness", re.I)
CENTRAL = re.compile(r"\bcentral\b|\bvda\b", re.I)


def _rs(n: int) -> str:
    return f"Rs {n:,}"


def area_of(question: str) -> tuple[str | None, str | None]:
    """(area, place) from 'Area B' or a city named in the question."""
    m = re.search(r"\barea\s*['\"]?([abc])\b", question, re.I)
    if m:
        return m.group(1).upper(), None
    for area, cities in (("A", AREA_A), ("B", AREA_B)):
        for c in sorted(cities, key=len, reverse=True):
            if re.search(r"\b" + re.escape(c) + r"\b", question, re.I):
                return area, c
    return None, None


def employment_of(question: str) -> str | None:
    for rx, name in EMPLOYMENT_WORDS:
        if re.search(rx, question, re.I):
            if name is None:  # watch and ward: armed or not
                armed = re.search(r"\bwith\s+arms?\b|\barmed\b", question, re.I) and not re.search(r"\bwithout\b|\bunarmed\b", question, re.I)
                return "Watch and ward with arms" if armed else "Watch and ward without arms"
            return name
    if re.search(r"\bwatch\s*(and|&)\s*ward\b", question, re.I):
        return "Watch and ward without arms"
    return None


def skill_of(question: str) -> int | None:
    return next((i for rx, i in SKILL_WORDS if re.search(rx, question, re.I)), None)


def answer(question: str) -> str | None:
    """A Central sphere minimum wage answer, or None when the question is not one this table settles."""
    if not (ASKS.search(question) and CENTRAL.search(question)):
        return None
    emp, (area, place), skill = employment_of(question), area_of(question), skill_of(question)
    if emp is None:
        return None  # e.g. "how is the VDA worked out": leave it to the documents
    where = f"Area {area}" + (f" ({place})" if place else "") if area else None
    lines = [f"Central sphere minimum wage from {EFFECTIVE}, per day (basic rate + VDA) [1]:", ""]
    mines = "above" in RATES.get(emp, {})
    lines.append(emp + (" – same rates in every area" if mines and where else f" – {where}" if where else ""))
    if emp in FLAT:
        areas = [area] if area else ["A", "B", "C"]
        for a in areas:
            b, v = FLAT[emp][a]
            lines.append(f"• {'' if area else f'Area {a}: '}{_rs(b + v)} (basic {_rs(b)} + VDA {_rs(v)}), all worker categories")
    else:
        table = RATES[emp]
        cols = ["above", "below"] if "above" in table else ([area] if area else ["A", "B", "C"])
        skills = [skill] if skill is not None else range(4)
        for i in skills:
            parts = []
            for c in cols:
                b, v = table[c][i]
                label = {"above": "above ground", "below": "below ground"}.get(c, "" if area else f"Area {c}")
                parts.append(f"{label + ': ' if label else ''}{_rs(b + v)} (basic {_rs(b)} + VDA {_rs(v)})")
            lines.append(f"• {SKILLS[i]}: " + "; ".join(parts))
    if not area and not mines:
        lines += ["", "Area A covers the largest cities (for example Delhi, Mumbai, Pune, Ahmedabad, Bengaluru, Chennai, "
                      "Hyderabad, Kolkata); Area B covers cities such as Surat, Vadodara, Rajkot, Nashik, Jaipur and Indore; "
                      "Area C is every other area."]
    lines += ["", "These rates apply only where the Central Government sets minimum wages (Central sphere). Employers in "
                  "the State sphere must follow their State Government's minimum wage notification."]
    return "\n".join(lines)


# --- Gujarat State sphere (Labour Commissioner, Gujarat: notice and circular of 5 Oct 2026) --------------------------
GJ_SOURCES = [
    {"n": 1, "doc": "minwages_gujarat-allowance_2026-10.md",
     "title": "Labour Commissioner, Gujarat State: special allowance under the Minimum Wages Act (No. ShA/6/T.3/2026/503-528)",
     "link": "sources/Gujarat Labour Commissioner special allowance 5 Oct 2026.pdf",
     "date": "5 October 2026; applies 1 Oct 2026 to 31 Mar 2027", "as_of": "5 October 2026", "reviewed": False},
    {"n": 2, "doc": "minwages_gujarat-contract_2026-10.md",
     "title": "Labour Commissioner, Gujarat State: contract labour minimum wage circular (No. ShA/6/T-3/2026/525)",
     "link": "sources/Gujarat Labour Commissioner contract labour wages circular 5 Oct 2026.pdf",
     "date": "5 October 2026; basic wages from 24 Apr 2023", "as_of": "5 October 2026", "reviewed": False},
]
GJ_SIX = ["brick", "zari", "garment", "salt", "tobacco", "bidi", "beedi", "agricultur", "farm"]
GJ_CONTRACT = [("Skilled", 474, 462), ("Semi-skilled", 462, 452), ("Unskilled", 452, 446)]  # basic, Zone 1 / Zone 2
GJ_ALLOWANCE = 72.50
GJ_ZONE1_CITIES = ["Ahmedabad", "Surat", "Vadodara", "Baroda", "Rajkot", "Bhavnagar", "Jamnagar", "Junagadh", "Gandhinagar"]
GUJARAT = re.compile(r"\bgujarat\b|\b(" + "|".join(GJ_ZONE1_CITIES) + r")\b", re.I)


def _money(x: float) -> str:
    return f"Rs {x:,.2f}".replace(".00", "")


def gujarat_answer(question: str) -> str | None:
    """Gujarat State minimum wages from the two circulars, or None when the question is not about them."""
    if not (ASKS.search(question) and GUJARAT.search(question)) or re.search(r"\bcentral\b", question, re.I):
        return None
    q = question.lower()
    city = next((c for c in GJ_ZONE1_CITIES if c.lower() in q), None)
    zone = 1 if city or re.search(r"\bzone[\s-]*1\b", q) else 2 if re.search(r"\bzone[\s-]*2\b|\brural\b|\bvillage\b", q) else None
    skill = skill_of(question)
    six = any(w in q for w in GJ_SIX)
    lines = ["Gujarat minimum wages (State sphere):", "",
             "Special allowance from 1 Oct 2026 to 31 Mar 2027, paid per day on top of the basic minimum wage [1]:"]
    first, second = ("• Brick making, zari, ready-made garments, salt, tobacco and bidi, and agriculture: Rs 158.50 per day",
                     "• The 46 scheduled employments, ship breaking, and sweeping and cleaning: Rs 72.50 per day")
    lines += [first, second] if six else [second, first]
    lines += ["", "The basic minimum wage of each scheduled employment is not in my sources; the Labour Commissioner, "
                  "Gujarat (col.gujarat.gov.in) publishes it.", "",
              "Contract labour in employments not in the Minimum Wages schedule (basic wage from 24 Apr 2023 + Rs 72.50 "
              "special allowance), per day [2]:"]
    rows = [r for i, r in enumerate(GJ_CONTRACT) if skill is None or {0: 2, 1: 1, 2: 0, 3: 0}[skill] == i]
    for name, z1, z2 in rows:
        if zone == 1:
            lines.append(f"• {name}: {_money(z1 + GJ_ALLOWANCE)} (basic {_money(z1)} + {_money(GJ_ALLOWANCE)})")
        elif zone == 2:
            lines.append(f"• {name}: {_money(z2 + GJ_ALLOWANCE)} (basic {_money(z2)} + {_money(GJ_ALLOWANCE)})")
        else:
            lines.append(f"• {name}: Zone 1 {_money(z1 + GJ_ALLOWANCE)} (basic {_money(z1)}); "
                         f"Zone 2 {_money(z2 + GJ_ALLOWANCE)} (basic {_money(z2)})")
    if zone == 1:
        lines.append(f"(Zone 1{f': {city} is a municipal corporation area' if city else ''}.)")
    lines += ["", "Zone 1 is the area within a municipal corporation, a municipality or an urban development authority; "
                  "Zone 2 is the rest of Gujarat.",
              "Employers in the Central sphere (for example railways, mines, ports and Central undertakings) follow the "
              "Central rates instead."]
    return "\n".join(lines)


# --- Other States' own rates (official notifications compiled 14 Dec 2026; app/data/state_wages.json) ----------------
import json
from pathlib import Path

STATE_TABLE = json.loads((Path(__file__).parent / "data" / "state_wages.json").read_text(encoding="utf-8"))["states"]


def state_rates_for(name: str | None) -> tuple[str, dict] | None:
    """The table entry for a State or UT name as app.regime names it ("Andaman and Nicobar" -> "... Islands")."""
    if not name:
        return None
    return next(((k, v) for k, v in STATE_TABLE.items() if k == name or k.startswith(name)), None)


def state_answer(question: str) -> tuple[str, list[dict]] | None:
    """A State's own minimum wages from its notification, with the official source, or None."""
    from app.regime import CITY_STATE, named_state  # app.regime imports nothing from here

    if not ASKS.search(question) or re.search(r"\bcentral\b", question, re.I):
        return None
    place = named_state(question)
    hit = state_rates_for(CITY_STATE.get(place, place))
    if not hit:
        return None
    name, d = hit
    lines = [f"{name}: minimum wages ({d['period']}) [1]", "",
             f"Covers: {d['basis']}", f"Rates in Rs, {d['unit']}:"]
    zones = d["zones"]
    for cat, vals in d["rates"].items():
        if len(zones) == 1:
            lines.append(f"• {cat}: {vals[0]}")
        else:
            lines.append(f"• {cat}: " + "; ".join(f"{z} {v}" for z, v in zip(zones, vals)))
    if d.get("note"):
        lines += ["", f"Note: {d['note']}"]
    lines += ["", f"Notification: {d['notification']}.",
              "Rates differ by employment and zone in many States: check the linked notification for your case."]
    source = {"n": 1, "doc": "app/data/state_wages.json", "title": f"{name}: {d['notification']}",
              "link": d["link"], "date": d["period"], "as_of": "compiled 14 Dec 2026", "reviewed": False}
    return "\n".join(lines), [source]


def central_fallback(question: str, state: str) -> str:
    """For a State whose own rates are not in the sources: the Central sphere rates, labelled as such."""
    area, place = area_of(question)
    where = f"Area {area}" + (f" ({place})" if place else "") if area else None
    head = [f"{state}'s own minimum wage rates are not in my sources. For reference, these are the Central sphere "
            f"rates from {EFFECTIVE} [1].",
            f"Important: Central rates apply only to Central sphere employers (for example railways, mines, ports, "
            f"airports and Central Government undertakings). Other employers in {state} must pay at least the rate in "
            f"{state}'s own notification, published by its Labour Department.", ""]
    if employment_of(question):  # a specific employment: the full Central answer for it
        body = answer(question + " (central)") or ""
        body = body.split("\n\n", 1)[1] if "\n\n" in body else body
        return "\n".join(head) + "\n" + body.split("\n\nThese rates apply only")[0]
    lines = ["Central sphere minimum wage per day (basic + VDA)" + (f", {where}" if where else "") + ":"]
    areas = [area] if area else ["A", "B", "C"]
    skill = skill_of(question)
    for emp in ("Agriculture", next(k for k in RATES if k.startswith("Construction"))):
        short = emp.split(" (")[0]
        for i in ([skill] if skill is not None else range(4)):
            vals = "; ".join((f"Area {a}: " if not area else "") + _rs(sum(RATES[emp][a][i])) for a in areas)
            lines.append(f"• {short}, {SKILLS[i].lower()}: {vals}")
    for emp in ("Sweeping and cleaning", "Watch and ward without arms", "Watch and ward with arms"):
        vals = "; ".join((f"Area {a}: " if not area else "") + _rs(sum(FLAT[emp][a])) for a in areas)
        lines.append(f"• {emp}: {vals}")
    if not area:
        lines += ["", "Area A covers the largest cities (for example Delhi, Mumbai, Kolkata, Pune, Hyderabad, Chennai); "
                      "Area B covers cities such as Surat, Jaipur, Indore and Nashik; Area C is every other area."]
    lines += ["", "For one type of work, name it (for example: unskilled construction worker in Kolkata)."]
    return "\n".join(head + lines)
