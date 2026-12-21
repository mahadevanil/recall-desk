"""Where raw records come from: the live NHTSA API or the bundled fixtures."""
import json
import random
import time
from collections.abc import Callable
from pathlib import Path

import httpx

from .contracts import Vehicle

BASE = "https://api.nhtsa.gov"
PATHS = {
    "recall": "/recalls/recallsByVehicle",
    "complaint": "/complaints/complaintsByVehicle",
}
RETRYABLE = {429, 500, 502, 503, 504}


class SourceError(RuntimeError):
    pass


def with_retry(call: Callable[[], httpx.Response], attempts: int = 4, base: float = 0.5,
               sleep: Callable[[float], None] = time.sleep) -> httpx.Response:
    """Exponential backoff with full jitter. Only retries failures that may pass on their own."""
    reason = ""
    for attempt in range(attempts):
        wait = random.uniform(0, base * 2**attempt)
        try:
            response = call()
            if response.status_code not in RETRYABLE:
                return response
            reason = f"HTTP {response.status_code}"
            hinted = response.headers.get("retry-after", "")
            if hinted.isdigit():
                wait = min(int(hinted), 30)
        except httpx.TransportError as error:
            reason = type(error).__name__
        if attempt < attempts - 1:
            sleep(wait)
    raise SourceError(f"gave up after {attempts} attempts ({reason})")


class NhtsaSource:
    def __init__(self, client: httpx.Client | None = None, sleep=time.sleep):
        self.client = client or httpx.Client(base_url=BASE, timeout=15)
        self.sleep = sleep

    def fetch(self, kind: str, vehicle: Vehicle) -> list[dict]:
        params = {"make": vehicle.make, "model": vehicle.model, "modelYear": vehicle.year}
        response = with_retry(lambda: self.client.get(PATHS[kind], params=params),
                              sleep=self.sleep)
        if response.status_code != 200:
            raise SourceError(f"{kind} request failed with HTTP {response.status_code}")
        body = response.json()
        results = body.get("results")
        if not isinstance(results, list):
            raise SourceError("response has no results list: the feed's schema changed")
        count = body.get("count", body.get("Count"))
        if count is not None and count != len(results):
            raise SourceError(f"feed says {count} records but sent {len(results)}")
        return results


class FixtureSource:
    """Invented vehicles and recalls in the live feed's shape. Not real safety data."""

    def __init__(self, folder: Path):
        self.folder = folder

    def all_vehicles(self) -> list[Vehicle]:
        return [Vehicle(**v) for v in json.loads((self.folder / "vehicles.json").read_text())]

    def fetch(self, kind: str, vehicle: Vehicle) -> list[dict]:
        rows = json.loads((self.folder / f"{kind}s.json").read_text())
        return [r for r in rows if r["_for"] == f"{vehicle.make}|{vehicle.model}|{vehicle.year}"]
