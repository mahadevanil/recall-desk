"""HTTP API. Roles are enforced here on the server, never only in the page."""
import json
import logging
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

import sqlalchemy as sa
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

from . import db
from .agent import CaseDesk, CaseError, Decision
from .answer import Answer, ask
from .config import Settings, User, load
from .contracts import Vehicle
from .ratelimit import RateLimiter

log = logging.getLogger("recalldesk")


class Question(BaseModel):
    vehicle: Vehicle
    question: str = Field(min_length=3, max_length=1000)


class NewCase(BaseModel):
    vehicle: Vehicle
    message: str = Field(min_length=3, max_length=1000)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    engine = db.connect(settings.database_url)
    desk = CaseDesk(engine, settings)
    limiter = RateLimiter(settings.rate_per_minute)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        desk.recover()
        yield
        desk.close()
        engine.dispose()

    app = FastAPI(title="Recall Desk", version="0.1.0", lifespan=lifespan)

    @app.middleware("http")
    async def trace(request: Request, call_next):
        request_id = uuid.uuid4().hex[:12]
        started = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            response.headers["x-request-id"] = request_id
            return response
        finally:
            log.info(json.dumps({
                "request_id": request_id, "method": request.method, "path": request.url.path,
                "status": status, "ms": round((time.perf_counter() - started) * 1000)}))

    @app.exception_handler(CaseError)
    async def case_error(_: Request, error: CaseError):
        return JSONResponse({"detail": str(error)}, status_code=error.status)

    def current_user(x_api_key: Annotated[str, Header()] = "") -> User:
        user = settings.api_keys.get(x_api_key)
        if not user:
            raise HTTPException(401, "missing or unknown API key")
        if not limiter.allow(user.name):
            raise HTTPException(429, "too many requests, try again shortly")
        return user

    Auth = Annotated[User, Depends(current_user)]

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def page() -> str:
        return Path(__file__).with_name("page.html").read_text(encoding="utf-8")

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/ready")
    def ready() -> dict:
        with engine.connect() as conn:
            count = conn.execute(sa.select(sa.func.count()).select_from(db.recalls)).scalar()
        if not count:
            raise HTTPException(503, "no recalls loaded, run: recalldesk ingest")
        return {"status": "ready", "recalls": count}

    @app.get("/vehicles")
    def list_vehicles(_: Auth) -> list[Vehicle]:
        v = db.vehicles
        with engine.connect() as conn:
            rows = conn.execute(sa.select(v.c.make, v.c.model, v.c.year).distinct()
                                .order_by(v.c.make, v.c.model, v.c.year)).mappings().all()
        return [Vehicle(**r) for r in rows]

    @app.post("/ask")
    def ask_route(body: Question, _: Auth) -> Answer:
        return ask(engine, settings, body.vehicle, body.question)

    @app.post("/cases", status_code=201)
    def open_case(body: NewCase, user: Auth) -> dict:
        return desk.open(user, body.vehicle, body.message)

    @app.get("/cases")
    def list_cases(_: Auth) -> list[dict]:
        return desk.list()

    @app.get("/cases/{case_id}")
    def get_case(case_id: str, _: Auth) -> dict:
        return desk.get(case_id)

    @app.post("/cases/{case_id}/decision")
    def decide(case_id: str, body: Decision, user: Auth) -> dict:
        return desk.decide(user, case_id, body)

    return app
