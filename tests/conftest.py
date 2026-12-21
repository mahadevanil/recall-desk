import os
from dataclasses import replace
from pathlib import Path

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from recalldesk import db
from recalldesk.agent import CaseDesk
from recalldesk.api import create_app
from recalldesk.config import User, load
from recalldesk.contracts import Vehicle
from recalldesk.ingest import ingest
from recalldesk.source import FixtureSource

ROOT = Path(__file__).parent.parent
STRADA = Vehicle(make="Veltra", model="Strada", year=2021)
TERRA = Vehicle(make="Norvik", model="Terra", year=2019)
AGENT = User("asha", "agent")
REVIEWER = User("ravi", "reviewer")


@pytest.fixture
def settings(tmp_path, monkeypatch):
    for name in list(os.environ):
        if name.startswith("RD_"):
            monkeypatch.delenv(name)
    # Set TEST_POSTGRES_URL to run the same suite on Postgres. Its tables are dropped.
    url = os.getenv("TEST_POSTGRES_URL") or f"sqlite:///{tmp_path}/test.db"
    return replace(load(), database_url=url, checkpoint_path=str(tmp_path / "checkpoints.db"))


@pytest.fixture
def engine(settings):
    engine = db.connect(settings.database_url)
    if engine.dialect.name == "postgresql":
        with engine.begin() as conn:
            conn.execute(sa.text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
        db.meta.create_all(engine)
    source = FixtureSource(ROOT / "data/fixtures")
    for vehicle in source.all_vehicles():
        for kind in ("recall", "complaint"):
            ingest(engine, source, kind, vehicle)
    yield engine
    engine.dispose()


@pytest.fixture
def desk(engine, settings):
    desk = CaseDesk(engine, settings)
    yield desk
    desk.close()


@pytest.fixture
def client(engine, settings):
    with TestClient(create_app(settings)) as client:
        yield client
