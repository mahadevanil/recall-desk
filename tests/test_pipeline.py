import json
from datetime import date

import httpx
import pytest
import sqlalchemy as sa
from conftest import ROOT, STRADA, TERRA
from typer.testing import CliRunner

from recalldesk import db
from recalldesk.cli import app
from recalldesk.contracts import digest, parse_date
from recalldesk.ingest import ingest, quarantine_summary
from recalldesk.safety import redact
from recalldesk.source import FixtureSource, NhtsaSource, SourceError


class ListSource:
    def __init__(self, rows):
        self.rows = rows

    def fetch(self, kind, vehicle):
        return self.rows


def rows(kind, vehicle=STRADA):
    return FixtureSource(ROOT / "data/fixtures").fetch(kind, vehicle)


def count(engine, table):
    with engine.connect() as conn:
        return conn.execute(sa.select(sa.func.count()).select_from(table)).scalar()


def test_second_run_changes_nothing(engine):
    before = [count(engine, t) for t in (db.recalls, db.complaints, db.vehicles, db.quarantine)]
    tally = ingest(engine, ListSource(rows("recall")), "recall", STRADA)
    assert tally == dict(fetched=5, inserted=0, updated=0, unchanged=4, quarantined=1)
    after = [count(engine, t) for t in (db.recalls, db.complaints, db.vehicles, db.quarantine)]
    assert before == after


def test_changed_record_is_updated_in_place(engine):
    row = dict(rows("recall")[0], Remedy="Dealers will replace the pump and the relay.")
    assert ingest(engine, ListSource([row]), "recall", STRADA)["updated"] == 1
    assert count(engine, db.recalls) == 16


def test_missing_field_is_quarantined_not_fatal(engine):
    broken = {k: v for k, v in rows("recall")[0].items() if k != "Remedy"}
    tally = ingest(engine, ListSource([broken, rows("recall")[1]]), "recall", STRADA)
    assert (tally["quarantined"], tally["unchanged"]) == (1, 1)


def test_quarantine_summary_counts_most_common_first(engine):
    # The fixtures quarantine 4 records, each for a different reason. Add 2 that share one.
    broken = [{k: v for k, v in row.items() if k != "Remedy"} for row in rows("recall")[:2]]
    ingest(engine, ListSource(broken), "recall", STRADA)
    summary = quarantine_summary(engine)
    assert summary[0] == ("recall", "Remedy: Field required", 2)
    assert [n for _, _, n in summary[1:]] == [1, 1, 1, 1]
    assert summary[1:] == sorted(summary[1:])           # ties ordered by kind, then reason
    assert sum(n for _, _, n in summary) == count(engine, db.quarantine)


def test_quarantine_command_prints_summary(engine, settings, monkeypatch):
    monkeypatch.setenv("RD_DATABASE_URL", settings.database_url)
    result = CliRunner().invoke(app, ["quarantine"])
    assert result.exit_code == 0, result.output
    assert "summary: String should have at least 10 characters" in result.output


def test_quarantine_command_on_empty_database(tmp_path, monkeypatch):
    monkeypatch.setenv("RD_DATABASE_URL", f"sqlite:///{tmp_path}/empty.db")
    result = CliRunner().invoke(app, ["quarantine"])
    assert result.exit_code == 0, result.output
    assert "quarantine is empty" in result.output


DEMO = {"type": "Vehicle", "productYear": "9999", "productMake": "TBD",
        "productModel": "TBD", "manufacturer": "ODI Demo Co"}


def new_complaint(products):
    return dict(rows("complaint")[0], odiNumber=99000999, products=products)


def test_demo_product_is_dropped_and_complaint_kept(engine):
    raw = new_complaint(rows("complaint")[0]["products"] + [DEMO])
    tally = ingest(engine, ListSource([raw]), "complaint", STRADA)
    assert (tally["inserted"], tally["quarantined"]) == (1, 0)
    with engine.connect() as conn:
        links = conn.execute(sa.select(db.vehicles.c.make, db.vehicles.c.year)
                             .where(db.vehicles.c.doc_id == "99000999")).all()
    assert links == [("VELTRA", 2021)]


def test_complaint_with_only_demo_products_stays_quarantined(engine):
    tally = ingest(engine, ListSource([new_complaint([DEMO])]), "complaint", STRADA)
    assert (tally["inserted"], tally["quarantined"]) == (0, 1)


def test_record_leaves_quarantine_once_contract_accepts_it(engine):
    raw = new_complaint(rows("complaint")[0]["products"] + [DEMO])
    with engine.begin() as conn:   # as the old contract left it
        db.insert_once(conn, db.quarantine, dict(
            raw_hash=digest(raw), kind="complaint", reason="year: old rule",
            raw={}, first_seen=db.now()))
    before = count(engine, db.quarantine)
    assert ingest(engine, ListSource([raw]), "complaint", STRADA)["inserted"] == 1
    assert count(engine, db.quarantine) == before - 1
    assert "year: old rule" not in [reason for _, reason, _ in quarantine_summary(engine)]


def test_one_campaign_can_cover_two_vehicles(engine):
    row = dict(rows("recall")[0], Make="NORVIK", Model="TERRA", ModelYear="2019")
    assert ingest(engine, ListSource([row]), "recall", TERRA)["unchanged"] == 1
    with engine.connect() as conn:
        linked = conn.execute(sa.select(db.vehicles.c.model).where(
            db.vehicles.c.doc_id == "99V001000")).scalars().all()
    assert sorted(linked) == ["STRADA", "TERRA"]


def test_personal_data_is_not_stored(engine):
    with engine.connect() as conn:
        stored = json.dumps([list(r) for r in conn.execute(sa.select(db.complaints.c.summary))])
        held = json.dumps([r[0] for r in conn.execute(sa.select(db.quarantine.c.raw))])
    for secret in ("owner@example.com", "555-201-3344", "1ABCD23E4FG567890", "9FAKEVIN"):
        assert secret not in stored + held


@pytest.mark.parametrize("text", ["+91 98765 43210", "9876543210", "(555) 201-3344"])
def test_phone_formats_are_redacted(text):
    assert redact(f"call {text} now") == "call [phone] now"


def test_ordinary_numbers_survive_redaction():
    text = "Noise at 30000 km, recall 21V215000, model year 2021"
    assert redact(text) == text


def test_date_order_differs_by_feed():
    assert parse_date("03/04/2021", day_first=True) == date(2021, 4, 3)
    assert parse_date("03/04/2021", day_first=False) == date(2021, 3, 4)
    assert parse_date("03/25/2021", day_first=True) == date(2021, 3, 25)


def live(responses):
    queue = iter(responses)

    def handler(request):
        item = next(queue)
        if isinstance(item, Exception):
            raise item
        return item
    client = httpx.Client(transport=httpx.MockTransport(handler), base_url="https://x.test")
    return NhtsaSource(client, sleep=lambda _: None)


def test_live_source_retries_then_succeeds():
    ok = httpx.Response(200, json={"Count": 1, "results": [{"a": 1}]})
    source = live([httpx.Response(503), httpx.ConnectTimeout("slow"), ok])
    assert source.fetch("recall", STRADA) == [{"a": 1}]


@pytest.mark.parametrize("responses,message", [
    ([httpx.Response(503)] * 4, "gave up after 4"),
    ([httpx.Response(404)], "HTTP 404"),
    ([httpx.Response(200, json={"items": []})], "schema changed"),
    ([httpx.Response(200, json={"count": 3, "results": []})], "feed says 3"),
])
def test_live_source_fails_loudly(responses, message):
    with pytest.raises(SourceError, match=message):
        live(responses).fetch("recall", STRADA)
