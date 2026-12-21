"""Hybrid search over recalls for one vehicle.

The vehicle filter is applied before ranking, so another car's recall can never be
returned however similar the wording. Two rankers are fused: BM25 for exact words and
character trigrams for typos and word endings."""
import math
import re
from collections import Counter
from dataclasses import dataclass

import sqlalchemy as sa

from . import db
from .contracts import Vehicle

STOP = set(
    "a an and any are as at be been being by can could did do does for from get goes had has have "
    "how i if in into is it its just me my need no not of off on or our out should so than that "
    "the their them then there these this to up was we went what when where which while who why "
    "will with would you your recall recalled recalls car vehicle dealer dealers free charge "
    "replace known defect problem fix status safe all after s t won don".split()
)
# Customer words mapped to the words recall notices use. Add only from the dev split.
SYNONYMS = {
    "seatbelt": "seat belt", "airbag": "air bag", "tyre": "tire", "windscreen": "windshield",
    "motorway": "driving", "stalls": "stall", "backing": "reverse", "picture": "image",
    "screen": "display", "wheel": "steering", "towing": "tow", "trailer": "tow hitch",
    "wiring": "harness", "dies": "stall", "ev": "battery", "back": "rear", "closed": "shut",
    "foggy": "fogged", "burst": "air loss", "lights": "headlights", "caught": "",
}


def tokens(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    expanded = " ".join(SYNONYMS.get(w, w) for w in words).split()
    return [stem(w) for w in expanded if w not in STOP]


def stem(word: str) -> str:
    for suffix in ("ing", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: -len(suffix)]
    return word


def trigrams(text: str) -> Counter:
    joined = f" {' '.join(tokens(text))} "
    return Counter(joined[i:i + 3] for i in range(len(joined) - 2))


@dataclass(frozen=True)
class Hit:
    doc_id: str
    score: float      # fused rank score, only for ordering
    coverage: float   # share of the question's meaning found in the document, 0 to 1
    doc: dict


def bm25(query: list[str], docs: list[list[str]], k1: float = 1.5, b: float = 0.75) -> list[float]:
    if not docs:
        return []
    average = sum(map(len, docs)) / len(docs) or 1
    seen_in = Counter(term for doc in docs for term in set(doc))
    scores = []
    for doc in docs:
        counts = Counter(doc)
        total = 0.0
        for term in set(query):
            tf = counts[term]
            if tf:
                idf = math.log(1 + (len(docs) - seen_in[term] + 0.5) / (seen_in[term] + 0.5))
                total += idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * len(doc) / average))
        scores.append(total)
    return scores


def cosine(a: Counter, b: Counter) -> float:
    dot = sum(n * b[g] for g, n in a.items())
    size = math.sqrt(sum(n * n for n in a.values())) * math.sqrt(sum(n * n for n in b.values()))
    return dot / size if size else 0.0


def fuse(rankings: list[list[float]], k: int = 60) -> list[float]:
    """Reciprocal rank fusion: combine rankers without comparing their raw scores."""
    fused = [0.0] * len(rankings[0])
    for scores in rankings:
        order = sorted(range(len(scores)), key=lambda i: -scores[i])
        for rank, i in enumerate(order):
            if scores[i] > 0:
                fused[i] += 1 / (k + rank + 1)
    return fused


def searchable(doc: dict) -> str:
    return f"{doc['component']} {doc['summary']} {doc['consequence']} {doc['remedy']}"


def recalls_for(engine: sa.Engine, vehicle: Vehicle) -> list[dict]:
    r, v = db.recalls, db.vehicles
    query = (
        sa.select(r).join(v, sa.and_(v.c.kind == "recall", v.c.doc_id == r.c.campaign))
        .where(v.c.make == vehicle.make, v.c.model == vehicle.model, v.c.year == vehicle.year)
        .order_by(r.c.campaign)
    )
    with engine.connect() as conn:
        return [dict(row._mapping) for row in conn.execute(query)]


def search(engine: sa.Engine, vehicle: Vehicle, question: str, limit: int = 3) -> list[Hit]:
    docs = recalls_for(engine, vehicle)
    query = tokens(question)
    if not docs or not query:
        return []
    texts = [searchable(d) for d in docs]
    bags = [tokens(t) for t in texts]
    grams = trigrams(question)
    fused = fuse([bm25(query, bags), [cosine(grams, trigrams(t)) for t in texts]])
    unique = set(query)
    hits = [
        Hit(d["campaign"], score, len(unique & set(bag)) / len(unique), d)
        for d, bag, score in zip(docs, bags, fused, strict=True) if score > 0
    ]
    return sorted(hits, key=lambda h: -h.score)[:limit]


def similar_complaints(engine: sa.Engine, vehicle: Vehicle, question: str,
                       limit: int = 3) -> list[dict]:
    """Owner reports are public, unverified text. They add context and never support an answer."""
    c, v = db.complaints, db.vehicles
    query = (
        sa.select(c.c.odi, c.c.components, c.c.summary, c.c.crash, c.c.fire)
        .join(v, sa.and_(v.c.kind == "complaint", v.c.doc_id == sa.cast(c.c.odi, sa.String)))
        .where(v.c.make == vehicle.make, v.c.model == vehicle.model, v.c.year == vehicle.year,
               c.c.suspicious.is_(False))
    )
    with engine.connect() as conn:
        rows = [dict(r._mapping) for r in conn.execute(query)]
    scores = bm25(tokens(question), [tokens(f"{r['components']} {r['summary']}") for r in rows])
    ranked = sorted(zip(scores, rows, strict=True), key=lambda pair: -pair[0])
    return [row for score, row in ranked if score > 0][:limit]
