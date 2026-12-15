"""Template answers from the facts store. No LLM call, so they are instant and exact."""
from dataclasses import dataclass, field
import re
from datetime import date

from app.facts.matcher import find_matches, is_expired

NOT_HELD = ("not in dataset", "not in knowledge files")
STATUS_NOTES = {
    "verified online": "Checked on the official site; the source document is not yet in the bot's library.",
    "verify": "This row still needs checking against the official source.",
    "not in dataset": "This item has not been collected yet: do not rely on it.",
}


@dataclass
class Answer:
    matched: bool
    text: str
    row_id: int | None = None
    related: list[dict] = field(default_factory=list)
    citations: list[str] = field(default_factory=list)
    score: float = 0.0
    form_hit: bool = False
    name_hits: int = 0


def _held(value: str | None) -> bool:
    return bool(value) and not value.lower().startswith(NOT_HELD)


def _fmt(d: date) -> str:
    return f"{d.day} {d:%b %Y}"


def status_note(status: str | None) -> str | None:
    s = (status or "").lower()
    if s.startswith("in dataset"):
        return None
    for prefix, note in STATUS_NOTES.items():
        if s.startswith(prefix):
            return note
    return None


def relief_line(row: dict, today: date) -> str | None:
    """Show a year-specific relief only while it is running (S1-3)."""
    relief, ends = row.get("relief"), row.get("relief_ends_on")
    if not _held(relief):
        return None
    if ends and ends < today:
        return f"Relief: the one-time relief ended on {_fmt(ends)}; the normal due date and fees apply."
    return f"Relief: {relief}" + (f" (circular: {row['circular']})" if row.get("circular") else "")


def render(row: dict, today: date, old_period: bool = False) -> str:
    title = row["compliance"] + (f" ({row['form']})" if row.get("form") else "")
    lines = [f"{title}: {row.get('act') or row.get('area')}"]
    due = row.get("due_rule")
    if _held(due):  # a rates row (minimum wages, TDS rates) holds rates, not a deadline, in this column
        if re.match(r"\s*rates?:", due, re.I):  # TDS rate rows already start with "Rate:" / "Rates:"
            lines.append(due.strip())
        else:
            label = "Rates" if re.match(r"\s*minimum rates", due, re.I) else "Due"
            lines.append(f"{label}: {due}")
    elif due:  # the register marks it as not collected yet
        lines.append("Due: no verified due date in the register yet.")
    relief = relief_line(row, today)
    if relief:
        lines.append(relief)
    if _held(row.get("penalty")):
        lines.append(f"Late fee / penalty: {row['penalty']}")
    if row.get("applicability"):
        lines.append(f"Applies to: {row['applicability']}")
    if row.get("jurisdiction") and row["jurisdiction"] != "All India":
        lines.append(f"Where: {row['jurisdiction']}")
    if is_expired(row, today) and not old_period:
        lines.append(f"Note: this rule applied until {_fmt(row['valid_until_date'])}; check the current rule.")
    note = status_note(row.get("status"))
    if note:
        lines.append(f"Caution: {note}")
    source = ", ".join(x for x in (row.get("law_section"), row.get("official_link")) if x)
    if source:
        lines.append(f"Source: {source}")
    return "\n".join(lines)


def answer_question(question: str, rows: list[dict], today: date | None = None, regime: str | None = None) -> Answer:
    from app.facts.matcher import row_regimes

    today = today or date.today()
    matches = find_matches(question, rows, today, regime=regime)
    if not matches:
        return Answer(False, "The compliance register has no entry that matches this question.")
    best = matches[0].row
    # Same obligation under another regime (e.g. 24Q under IT Act 1961 and Form 138 under IT Act 2025).
    siblings = [r for r in rows if r["compliance"] == best["compliance"] and r["id"] != best["id"]]
    others = siblings + [m.row for m in matches[1:] if m.row not in siblings]
    related = [
        {"id": r["id"], "compliance": r["compliance"], "form": r.get("form"), "old_rule": is_expired(r, today)}
        for r in others[:4]
    ]
    text = render(best, today, old_period=bool(regime and regime in row_regimes(best)))
    if related:
        text += "\nRelated: " + "; ".join(
            f"#{r['id']} {r['compliance']}" + (f" ({r['form']})" if r["form"] else "")
            + (" (old rule)" if r["old_rule"] else "") for r in related)
    citations = [best["official_link"]] if best.get("official_link") else []
    return Answer(True, text, best["id"], related, citations, matches[0].score, matches[0].form_hit,
                  matches[0].name_hits)
