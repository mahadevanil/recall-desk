"""Schema. SQLite for a laptop, Postgres when deployed; the same code runs on both."""
from datetime import UTC, datetime

import sqlalchemy as sa

meta = sa.MetaData()


def now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


recalls = sa.Table(
    "recalls", meta,
    sa.Column("campaign", sa.String(12), primary_key=True),
    sa.Column("manufacturer", sa.Text, nullable=False),
    sa.Column("component", sa.Text, nullable=False),
    sa.Column("summary", sa.Text, nullable=False),
    sa.Column("consequence", sa.Text, nullable=False),
    sa.Column("remedy", sa.Text, nullable=False),
    sa.Column("reported_on", sa.Date, nullable=False),
    sa.Column("park_it", sa.Boolean, nullable=False),
    sa.Column("park_outside", sa.Boolean, nullable=False),
    sa.Column("content_hash", sa.String(64), nullable=False),
)
complaints = sa.Table(
    "complaints", meta,
    sa.Column("odi", sa.Integer, primary_key=True, autoincrement=False),
    sa.Column("manufacturer", sa.Text, nullable=False),
    sa.Column("components", sa.Text, nullable=False),
    sa.Column("summary", sa.Text, nullable=False),
    sa.Column("crash", sa.Boolean, nullable=False),
    sa.Column("fire", sa.Boolean, nullable=False),
    sa.Column("injuries", sa.Integer, nullable=False),
    sa.Column("deaths", sa.Integer, nullable=False),
    sa.Column("filed_on", sa.Date, nullable=False),
    sa.Column("suspicious", sa.Boolean, nullable=False),
    sa.Column("content_hash", sa.String(64), nullable=False),
)
# One campaign or complaint can cover many vehicles, so the link is its own table.
vehicles = sa.Table(
    "vehicles", meta,
    sa.Column("kind", sa.String(10), primary_key=True),
    sa.Column("doc_id", sa.String(20), primary_key=True),
    sa.Column("make", sa.String(60), primary_key=True),
    sa.Column("model", sa.String(80), primary_key=True),
    sa.Column("year", sa.Integer, primary_key=True, autoincrement=False),
    sa.Index("ix_vehicle_lookup", "make", "model", "year"),
)
quarantine = sa.Table(
    "quarantine", meta,
    sa.Column("raw_hash", sa.String(64), primary_key=True),
    sa.Column("kind", sa.String(10), nullable=False),
    sa.Column("reason", sa.Text, nullable=False),
    sa.Column("raw", sa.JSON, nullable=False),
    sa.Column("first_seen", sa.DateTime, nullable=False),
)
runs = sa.Table(
    "ingest_runs", meta,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("kind", sa.String(10), nullable=False),
    sa.Column("vehicle", sa.Text, nullable=False),
    sa.Column("fetched", sa.Integer, nullable=False),
    sa.Column("inserted", sa.Integer, nullable=False),
    sa.Column("updated", sa.Integer, nullable=False),
    sa.Column("unchanged", sa.Integer, nullable=False),
    sa.Column("quarantined", sa.Integer, nullable=False),
    sa.Column("finished_at", sa.DateTime, nullable=False),
)
cases = sa.Table(
    "cases", meta,
    sa.Column("id", sa.String(36), primary_key=True),
    sa.Column("created_by", sa.String(60), nullable=False),
    sa.Column("created_at", sa.DateTime, nullable=False),
    sa.Column("make", sa.String(60), nullable=False),
    sa.Column("model", sa.String(80), nullable=False),
    sa.Column("year", sa.Integer, nullable=False),
    sa.Column("message", sa.Text, nullable=False),
    sa.Column("status", sa.String(20), nullable=False),
    sa.Column("proposal", sa.JSON),
)
# The unique key is what makes a retried action safe.
actions = sa.Table(
    "actions", meta,
    sa.Column("idempotency_key", sa.String(80), primary_key=True),
    sa.Column("case_id", sa.String(36), sa.ForeignKey("cases.id"), nullable=False),
    sa.Column("type", sa.String(30), nullable=False),
    sa.Column("payload", sa.JSON, nullable=False),
    sa.Column("executed_at", sa.DateTime, nullable=False),
)
audit = sa.Table(
    "audit", meta,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("case_id", sa.String(36), nullable=False, index=True),
    sa.Column("at", sa.DateTime, nullable=False),
    sa.Column("actor", sa.String(60), nullable=False),
    sa.Column("event", sa.String(40), nullable=False),
    sa.Column("detail", sa.JSON, nullable=False),
)


def connect(url: str) -> sa.Engine:
    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    engine = sa.create_engine(url, connect_args=args, pool_pre_ping=True)
    meta.create_all(engine)
    return engine


def insert_once(conn: sa.Connection, table: sa.Table, row: dict) -> bool:
    """Insert unless the primary key exists. True when a row was written."""
    if conn.dialect.name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    else:
        from sqlalchemy.dialects.sqlite import insert
    # RETURNING, not rowcount: rowcount is -1 for this statement on Postgres.
    statement = insert(table).values(**row).on_conflict_do_nothing()
    return conn.execute(statement.returning(*table.primary_key.columns)).first() is not None
