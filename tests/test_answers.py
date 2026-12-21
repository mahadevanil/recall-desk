import json
from dataclasses import replace

import httpx
import pytest
from conftest import ROOT, STRADA, TERRA

from recalldesk.answer import ask
from recalldesk.contracts import Vehicle
from recalldesk.evaluate import evaluate, gate
from recalldesk.retrieval import search

PUMP = "My car stalls. Is there a fuel pump recall?"


def model(content):
    reply = {"choices": [{"message": {"content": content}}]}
    return httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=reply)))


def claims(text, *citations):
    return json.dumps({"claims": [{"text": text, "citations": list(citations)}]})


@pytest.fixture
def with_llm(settings):
    return replace(settings, llm_base_url="https://llm.test/v1", llm_model="test-model")


def test_answer_cites_the_right_recall(engine, settings):
    result = ask(engine, settings, STRADA, PUMP)
    assert {c for x in result.claims for c in x.citations} == {"99V001000"}


def test_other_vehicles_never_leak(engine):
    # TERRA has no fuel pump recall, STRADA does.
    strada_only = {"99V001000", "99V002000", "99V003000", "99V004000"}
    assert not strada_only & {h.doc_id for h in search(engine, TERRA, "fuel pump brake camera")}


def test_unknown_vehicle_abstains(engine, settings):
    result = ask(engine, settings, Vehicle(make="Orbita", model="Luna", year=2020), PUMP)
    assert result.abstained and "does not prove" in result.text


def test_park_warnings_are_shown(engine, settings):
    assert "Do not drive" in ask(engine, settings, TERRA, "airbag inflator").warnings[0]
    assert "Park outside" in ask(engine, settings, TERRA, "tow hitch harness fire").warnings[0]


def test_good_model_draft_is_used(engine, with_llm):
    draft = claims("The fuel pump impeller can swell and bind.", "99V001000")
    result = ask(engine, with_llm, STRADA, PUMP, model(draft))
    assert result.generator.startswith("test-model") and not result.warnings


@pytest.mark.parametrize("draft", [
    claims("The fuel pump may fail.", "99V999000"),                        # invented citation
    claims("See 98V123000 about the fuel pump may fail.", "99V001000"),    # invented in the text
    claims("You are owed a full refund of 5000 dollars today.", "99V001000"),  # unsupported
    "Sure! The pump is recalled.",                                         # not JSON
    '{"claims": [{"text": "The fuel pump may fail.", "citations": []}]}',  # uncited
])
def test_bad_model_drafts_fall_back_to_source_text(engine, with_llm, draft):
    result = ask(engine, with_llm, STRADA, PUMP, model(draft))
    assert result.generator == "extractive"
    assert "refund" not in result.text and "99V999000" not in result.text


def test_model_outage_falls_back(engine, with_llm):
    down = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    assert ask(engine, with_llm, STRADA, PUMP, down).generator == "extractive"


def test_release_gate_passes_on_test_split(engine, settings):
    report = evaluate(engine, settings, ROOT / "evals/golden.jsonl", "test")
    assert gate(report, json.loads((ROOT / "evals/thresholds.json").read_text())) == []


def test_gate_blocks_a_regression():
    assert gate({"wrong_answer_rate": 0.2}, {"wrong_answer_rate": {"max": 0.05}})
    assert gate({"valid_citation_rate": None}, {"valid_citation_rate": {"min": 1}})
