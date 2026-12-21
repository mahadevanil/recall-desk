import asyncio
import importlib
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from recalldesk.api import create_app
from recalldesk.config import load

ASHA = {"x-api-key": "demo-agent-key"}
RAVI = {"x-api-key": "demo-reviewer-key"}
CAR = {"make": "veltra", "model": "strada", "year": 2021}


def test_every_data_route_needs_a_key(client):
    for method, path in [("get", "/vehicles"), ("post", "/ask"), ("get", "/cases"),
                         ("post", "/cases"), ("get", "/cases/x"), ("post", "/cases/x/decision")]:
        assert getattr(client, method)(path).status_code == 401, path
    assert client.get("/health").status_code == client.get("/ready").status_code == 200


def test_full_case_over_http(client):
    body = {"vehicle": CAR, "message": "Is there a fuel pump recall?"}
    case = client.post("/cases", json=body, headers=ASHA)
    assert case.status_code == 201
    url = f"/cases/{case.json()['id']}/decision"
    assert client.post(url, json={"verdict": "approve"}, headers=ASHA).status_code == 403
    assert client.post(url, json={"verdict": "approve"}, headers=RAVI).json()["status"] == "done"
    assert client.post(url, json={"verdict": "approve"}, headers=RAVI).status_code == 409
    assert client.get("/cases/nope", headers=ASHA).status_code == 404


def test_bad_input_is_rejected(client):
    bad = {"vehicle": dict(CAR, year=1800), "question": "hello there"}
    assert client.post("/ask", json=bad, headers=ASHA).status_code == 422


def test_rate_limit(engine, settings):
    with TestClient(create_app(replace(settings, rate_per_minute=2))) as client:
        codes = [client.get("/cases", headers=ASHA).status_code for _ in range(3)]
    assert codes == [200, 200, 429]


def test_production_refuses_demo_keys(monkeypatch):
    monkeypatch.setenv("RD_ENV", "prod")
    with pytest.raises(RuntimeError):
        load()
    monkeypatch.setenv("RD_API_KEYS", "asha:demo-agent-key:agent")
    with pytest.raises(RuntimeError):
        load()


def test_mcp_tools_are_read_only(engine, settings, monkeypatch):
    monkeypatch.setenv("RD_DATABASE_URL", settings.database_url)
    module = importlib.import_module("recalldesk.mcp_server")
    names = {tool.name for tool in asyncio.run(module.server.list_tools())}
    assert names == {"list_recalls", "ask_recalls"}
    assert len(module.list_recalls("veltra", "strada", 2021)) == 4
