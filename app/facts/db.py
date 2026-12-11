"""Facts store: one row per register obligation (SQLite or PostgreSQL via SQLAlchemy)."""
from sqlalchemy import Column, Date, Integer, MetaData, String, Table, Text, create_engine, select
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


def get_engine(url: str) -> Engine:
    engine = create_engine(url, future=True)
    metadata.create_all(engine)
    return engine


def load_rows(engine: Engine) -> list[dict]:
    with engine.connect() as conn:
        return [dict(r._mapping) for r in conn.execute(select(obligations).order_by(obligations.c.id))]
