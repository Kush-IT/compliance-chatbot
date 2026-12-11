"""Facts store: one row per register obligation (SQLite or PostgreSQL via SQLAlchemy)."""
from sqlalchemy import Column, Date, DateTime, Integer, MetaData, String, Table, Text, create_engine, func, select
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


def get_engine(url: str) -> Engine:
    engine = create_engine(url, future=True)
    metadata.create_all(engine)
    return engine


def load_rows(engine: Engine) -> list[dict]:
    with engine.connect() as conn:
        return [dict(r._mapping) for r in conn.execute(select(obligations).order_by(obligations.c.id))]
