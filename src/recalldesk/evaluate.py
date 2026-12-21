"""Score the golden set and block a release that falls below the thresholds."""
import json
from pathlib import Path

from .answer import Claim, Draft, RejectedDraft, ask, validate
from .contracts import Vehicle
from .retrieval import search


def evaluate(engine, settings, golden: Path, split: str) -> dict:
    cases = [json.loads(line) for line in golden.read_text().splitlines() if line.strip()]
    cases = [c for c in cases if split in ("all", c["split"])]
    if not cases:
        raise ValueError(f"no golden cases in split {split!r}")
    failures, latencies = [], []
    top1 = top3 = right = wrong = cited_ok = answered = abstained_ok = 0
    reciprocal = 0.0
    positives = [c for c in cases if c["expected"]]
    for case in cases:
        vehicle = Vehicle(**case["vehicle"])
        ranked = [h.doc_id for h in search(engine, vehicle, case["question"])]
        answer = ask(engine, settings, vehicle, case["question"])
        latencies.append(answer.latency_ms)
        cited = {c for claim in answer.claims for c in claim.citations}
        if not answer.abstained:
            answered += 1
            hits = search(engine, vehicle, case["question"])
            try:
                validate(Draft(claims=[Claim(**c.model_dump()) for c in answer.claims]), hits)
                cited_ok += 1
            except RejectedDraft:
                pass
        expected = case["expected"]
        if expected:
            top1 += ranked[:1] == [expected]
            top3 += expected in ranked
            reciprocal += 1 / (ranked.index(expected) + 1) if expected in ranked else 0
            ok = cited == {expected}
            right += ok
            wrong += bool(cited) and not ok
        else:
            ok = answer.abstained
            abstained_ok += ok
            wrong += not ok
        if not ok:
            failures.append({"id": case["id"], "question": case["question"],
                             "expected": expected or "abstain", "got": sorted(cited) or "abstain"})
    negatives = len(cases) - len(positives)
    latencies.sort()
    return {
        "split": split, "cases": len(cases),
        "recall_at_1": round(top1 / len(positives), 3),
        "recall_at_3": round(top3 / len(positives), 3),
        "mrr": round(reciprocal / len(positives), 3),
        "correct_answer_rate": round(right / len(positives), 3),
        "correct_abstain_rate": round(abstained_ok / negatives, 3) if negatives else None,
        "wrong_answer_rate": round(wrong / len(cases), 3),
        "valid_citation_rate": round(cited_ok / answered, 3) if answered else None,
        "p95_latency_ms": latencies[min(len(latencies) - 1, int(len(latencies) * 0.95))],
        "failures": failures,
    }


def gate(report: dict, thresholds: dict) -> list[str]:
    broken = []
    for name, limit in thresholds.items():
        value = report[name]
        if "min" in limit and (value is None or value < limit["min"]):
            broken.append(f"{name} is {value}, needs at least {limit['min']}")
        if "max" in limit and (value is None or value > limit["max"]):
            broken.append(f"{name} is {value}, must be at most {limit['max']}")
    return broken
