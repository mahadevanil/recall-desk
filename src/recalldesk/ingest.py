"""Idempotent ingestion: run it twice and the second run changes nothing."""
import sqlalchemy as sa
from pydantic import ValidationError

from . import db
from .contracts import CONTRACTS, Vehicle, digest
from .safety import redact

TABLES = {"recall": (db.recalls, "campaign"), "complaint": (db.complaints, "odi")}


class ReconciliationError(RuntimeError):
    pass


def _reason(error: ValidationError) -> str:
    return "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors())


def quarantine_summary(engine: sa.Engine) -> list[tuple[str, str, int]]:
    """(kind, reason, count) for quarantined rows, most common first."""
    q = db.quarantine.c
    n = sa.func.count().label("n")
    query = (sa.select(q.kind, q.reason, n).group_by(q.kind, q.reason)
             # kind and reason break ties, so SQLite and Postgres return the same order.
             .order_by(sa.desc(n), q.kind, q.reason))
    with engine.connect() as conn:
        return [tuple(row) for row in conn.execute(query)]


def ingest(engine: sa.Engine, source, kind: str, vehicle: Vehicle) -> dict:
    """Fetch, validate, upsert and reconcile one vehicle in a single transaction."""
    raw_rows = source.fetch(kind, vehicle)
    table, pk = TABLES[kind]
    tally = dict(fetched=len(raw_rows), inserted=0, updated=0, unchanged=0, quarantined=0)
    with engine.begin() as conn:
        for raw in raw_rows:
            try:
                record = CONTRACTS[kind].model_validate(raw)
                links = record.vehicles()
                row = record.row()
            except (ValidationError, ValueError) as error:
                reason = _reason(error) if isinstance(error, ValidationError) else str(error)
                safe = {k: redact(v) if isinstance(v, str) else v
                        for k, v in raw.items() if k != "vin"}
                db.insert_once(conn, db.quarantine, dict(
                    raw_hash=digest(raw), kind=kind, reason=reason, raw=safe,
                    first_seen=db.now()))
                tally["quarantined"] += 1
                continue
            # A record that failed under an older contract and passes now leaves quarantine.
            # Matched by raw hash, so a record NHTSA has since edited is not matched.
            conn.execute(db.quarantine.delete().where(db.quarantine.c.raw_hash == digest(raw)))
            old = conn.execute(
                sa.select(table.c.content_hash).where(table.c[pk] == row[pk])).scalar()
            if old is None:
                conn.execute(table.insert().values(**row))
                tally["inserted"] += 1
            elif old != row["content_hash"]:
                conn.execute(table.update().where(table.c[pk] == row[pk]).values(**row))
                tally["updated"] += 1
            else:
                tally["unchanged"] += 1
            for link in links:
                db.insert_once(conn, db.vehicles,
                               dict(kind=kind, doc_id=record.key(), **link.model_dump()))
        accounted = sum(v for k, v in tally.items() if k != "fetched")
        if accounted != tally["fetched"]:
            raise ReconciliationError(f"fetched {tally['fetched']}, accounted for {accounted}")
        conn.execute(db.runs.insert().values(
            kind=kind, vehicle=f"{vehicle.year} {vehicle.make} {vehicle.model}",
            finished_at=db.now(), **tally))
    return tally
