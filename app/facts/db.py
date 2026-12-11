"""Facts store: one row per register obligation (SQLite or PostgreSQL via SQLAlchemy)."""
from sqlalchemy import (Column, Date, DateTime, Integer, MetaData, String, Table, Text, create_engine, func, inspect,
                        select, text)
from sqlalchemy.engine import Engine

metadata = MetaData()

obligations = Table(
    "obligations",
    metadata,
    Column("id", Integer, primary_key=True),  # the register's "#" column
    Column("area", String(80)),
    Column("compliance", Text),
    Column("form", Text),
    Column("act", Text),
    Column("applicability", Text),
    Column("jurisdiction", Text),
    Column("frequency", Text),
    Column("due_rule", Text),
    Column("relief", Text),
    Column("circular", Text),
    Column("effective_from", Text),
    Column("valid_until", Text),
    Column("penalty", Text),
    Column("law_section", Text),
    Column("status", Text),
    Column("official_link", Text),
    Column("source", Text),
    Column("relief_ends_on", Date),    # parsed from "Relief ends 31 Dec 2026"
    Column("valid_until_date", Date),  # parsed from "31 Mar 2026 (deductions)" etc.
)

# Answer ratings from users (S3-3), exported for the expert with scripts/export_feedback.py.
feedback = Table(
    "feedback",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("created_at", DateTime, server_default=func.now()),
    Column("question", Text, nullable=False),
    Column("answer", Text, nullable=False),
    Column("source", String(20)),     # register, documents or none
    Column("sources", Text),          # JSON list of cited sources
    Column("rating", Integer, nullable=False),  # 1 = helpful, -1 = not helpful
    Column("comment", Text),
    Column("reviewed", String(20), server_default="new"),  # for the expert: new / correct / wrong
)

# Answers taken live from official websites, waiting for the expert. Approved pages go into the knowledge files.
web_review = Table(
    "web_review",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("created_at", DateTime, server_default=func.now()),
    Column("question", Text, nullable=False),
    Column("answer", Text, nullable=False),
    Column("sources", Text),          # JSON: cited pages with link and fetch date
    Column("passages", Text),         # JSON: the exact text the answer was built from
    Column("status", String(20), server_default="new"),  # new / approved / rejected
)


# Changes found by the daily update (app/web/daily.py): new notifications, due-date changes. For the expert;
# the register is never edited automatically.
site_updates = Table(
    "site_updates",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("found_on", Date, nullable=False),
    Column("url", Text, nullable=False),
    Column("title", Text),
    Column("site", String(40)),
    Column("change", String(20)),      # new page / changed page
    Column("kind", String(40)),        # notification, circular, advisory, ... or page
    Column("due_date", String(5)),     # "yes" when it talks about due dates, extensions or late fees
    Column("register_rows", Text),     # register rows it may affect, e.g. "#5 GSTR-3B"
    Column("excerpt", Text),           # the lines that triggered it
    Column("status", String(20), server_default="new"),  # new / approved / rejected (S6-2)
    Column("page_file", Text),         # the held copy in data/site_index/quarantine, released on approval
    Column("importance", Integer),     # 0 = routine page change; higher = due dates, register rows, notifications
    Column("reviewed_on", Date),
    Column("note", Text),              # the expert's note, e.g. "register #5 updated"
)


def get_engine(url: str) -> Engine:
    engine = create_engine(url, future=True)
    metadata.create_all(engine)
    add_missing_columns(engine)
    return engine


def add_missing_columns(engine: Engine) -> None:
    """create_all() does not change existing tables: add columns that later sprints introduced."""
    insp = inspect(engine)
    for table in metadata.sorted_tables:
        if not insp.has_table(table.name):
            continue
        have = {c["name"] for c in insp.get_columns(table.name)}
        for col in table.columns:
            if col.name not in have:
                with engine.begin() as conn:
                    conn.execute(text(f"ALTER TABLE {table.name} ADD COLUMN {col.name} {col.type.compile(engine.dialect)}"))


def load_rows(engine: Engine) -> list[dict]:
    with engine.connect() as conn:
        return [dict(r._mapping) for r in conn.execute(select(obligations).order_by(obligations.c.id))]
