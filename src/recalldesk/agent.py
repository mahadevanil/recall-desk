"""Case workflow: triage, research, propose, wait for a person, execute once.

The graph pauses at `approve` and its state is saved, so a restart does not lose a case.
The model never chooses or runs an action. Fixed rules propose one, a reviewer decides."""
import sqlite3
import uuid
from typing import Literal, TypedDict

import sqlalchemy as sa
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from pydantic import BaseModel, Field

from . import db
from .answer import ask
from .config import Settings, User
from .contracts import Vehicle
from .safety import redact


class CaseError(Exception):
    """A request that breaks a workflow rule. `status` maps to the HTTP code."""

    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status


class Decision(BaseModel):
    verdict: Literal["approve", "reject"]
    note: str = Field(default="", max_length=500)
    reply: str | None = Field(default=None, min_length=1, max_length=2000)


class State(TypedDict, total=False):
    case_id: str
    vehicle: dict
    message: str
    answer: dict
    proposal: dict
    decision: dict


def propose(answer: dict) -> dict:
    """Fixed rules, so the same evidence always gives the same proposal."""
    recalls = sorted({c for claim in answer["claims"] for c in claim["citations"]})
    reply = " ".join([*answer["warnings"], answer["text"]])
    if answer["urgent"]:
        kind, risk = "escalate_safety", "high"
        reply = "Stop driving the vehicle and contact your dealer now. " + reply
    elif answer["abstained"]:
        kind, risk = "manual_review", "medium"
    else:
        kind, risk = "book_recall_repair", "medium"
    return {"type": kind, "risk": risk, "recalls": recalls, "reply": reply,
            "flagged": answer["flagged"]}


class CaseDesk:
    def __init__(self, engine: sa.Engine, settings: Settings):
        self.engine, self.settings = engine, settings
        self._pool = None
        if settings.database_url.startswith("postgresql://"):
            from langgraph.checkpoint.postgres import PostgresSaver
            from psycopg.rows import dict_row
            from psycopg_pool import ConnectionPool
            self._pool = ConnectionPool(settings.database_url, open=True, max_size=5,
                                        kwargs={"autocommit": True, "prepare_threshold": 0,
                                                "row_factory": dict_row})
            saver = PostgresSaver(self._pool)
        else:
            self._conn = sqlite3.connect(settings.checkpoint_path, check_same_thread=False)
            saver = SqliteSaver(self._conn)
        saver.setup()
        graph = StateGraph(State)
        graph.add_node("research", self._research)
        graph.add_node("propose", self._propose)
        graph.add_node("approve", self._approve)
        graph.add_node("execute", self._execute)
        graph.add_edge(START, "research")
        graph.add_edge("research", "propose")
        graph.add_edge("propose", "approve")
        graph.add_conditional_edges(
            "approve", lambda s: "execute" if s["decision"]["verdict"] == "approve" else END)
        graph.add_edge("execute", END)
        self.graph = graph.compile(checkpointer=saver)

    def close(self) -> None:
        if self._pool:
            self._pool.close()
        else:
            self._conn.close()

    # Graph nodes ---------------------------------------------------------------
    def _research(self, state: State) -> dict:
        result = ask(self.engine, self.settings, Vehicle(**state["vehicle"]), state["message"])
        return {"answer": result.model_dump()}

    def _propose(self, state: State) -> dict:
        return {"proposal": propose(state["answer"])}

    def _approve(self, state: State) -> dict:
        # This node runs again from its first line on resume, so it must stay free of writes.
        return {"decision": interrupt(state["proposal"])}

    def _execute(self, state: State) -> dict:
        """Record the action in an outbox. A real deployment delivers from that table."""
        case_id, proposal = state["case_id"], state["proposal"]
        payload = dict(proposal, reply=state["decision"].get("reply") or proposal["reply"])
        with self.engine.begin() as conn:
            wrote = db.insert_once(conn, db.actions, dict(
                idempotency_key=f"{case_id}:{proposal['type']}", case_id=case_id,
                type=proposal["type"], payload=payload, executed_at=db.now()))
            if wrote:
                conn.execute(db.cases.update().where(db.cases.c.id == case_id)
                             .values(status="done"))
                self._log(conn, case_id, "system", "action_executed", {"type": proposal["type"]})
        return {}

    # Operations ----------------------------------------------------------------
    @staticmethod
    def _log(conn: sa.Connection, case_id: str, actor: str, event: str, detail: dict) -> None:
        conn.execute(db.audit.insert().values(
            case_id=case_id, at=db.now(), actor=actor, event=event, detail=detail))

    def open(self, user: User, vehicle: Vehicle, message: str) -> dict:
        case_id, message = str(uuid.uuid4()), redact(message)
        with self.engine.begin() as conn:
            conn.execute(db.cases.insert().values(
                id=case_id, created_by=user.name, created_at=db.now(), message=message,
                status="researching", **vehicle.model_dump()))
            self._log(conn, case_id, user.name, "case_opened", {})
        self.graph.invoke({"case_id": case_id, "vehicle": vehicle.model_dump(),
                           "message": message}, self._config(case_id))
        return self._sync_proposal(case_id)

    def _sync_proposal(self, case_id: str) -> dict:
        proposal = self.graph.get_state(self._config(case_id)).values["proposal"]
        with self.engine.begin() as conn:
            moved = conn.execute(
                db.cases.update()
                .where(db.cases.c.id == case_id, db.cases.c.status == "researching")
                .values(status="pending", proposal=proposal)).rowcount
            if moved:
                self._log(conn, case_id, "system", "action_proposed",
                          {"type": proposal["type"], "risk": proposal["risk"]})
        return self.get(case_id)

    def decide(self, user: User, case_id: str, decision: Decision) -> dict:
        case = self.get(case_id)
        if user.role != "reviewer":
            raise CaseError("only a reviewer can decide a case", 403)
        if user.name == case["created_by"]:
            raise CaseError("you cannot decide a case you opened", 403)
        status = "approved" if decision.verdict == "approve" else "rejected"
        with self.engine.begin() as conn:
            # The status check is inside the UPDATE, so two reviewers cannot both win.
            won = conn.execute(
                db.cases.update().where(db.cases.c.id == case_id, db.cases.c.status == "pending")
                .values(status=status)).rowcount
            if not won:
                raise CaseError(f"case is {case['status']}, not pending")
            self._log(conn, case_id, user.name, f"case_{status}", decision.model_dump())
        self._resume(case_id, decision.model_dump())
        return self.get(case_id)

    def _resume(self, case_id: str, decision: dict) -> None:
        if self.graph.get_state(self._config(case_id)).next == ("approve",):
            self.graph.invoke(Command(resume=decision), self._config(case_id))
        else:
            self.graph.invoke(None, self._config(case_id))

    def recover(self) -> int:
        """Finish cases that a crash left between two steps. Runs at startup."""
        with self.engine.connect() as conn:
            stuck = conn.execute(sa.select(db.cases).where(
                db.cases.c.status.in_(["researching", "approved"]))).mappings().all()
        for case in stuck:
            config = self._config(case["id"])
            if case["status"] == "approved":
                with self.engine.connect() as conn:
                    decision = conn.execute(sa.select(db.audit.c.detail).where(
                        db.audit.c.case_id == case["id"],
                        db.audit.c.event == "case_approved")).scalar_one()
                self._resume(case["id"], decision)
                continue
            snapshot = self.graph.get_state(config)
            if not snapshot.values:
                vehicle = {k: case[k] for k in ("make", "model", "year")}
                self.graph.invoke({"case_id": case["id"], "vehicle": vehicle,
                                   "message": case["message"]}, config)
            elif snapshot.next != ("approve",):
                self.graph.invoke(None, config)
            self._sync_proposal(case["id"])
        return len(stuck)

    def get(self, case_id: str) -> dict:
        with self.engine.connect() as conn:
            row = conn.execute(
                sa.select(db.cases).where(db.cases.c.id == case_id)).mappings().first()
            if not row:
                raise CaseError("no such case", 404)
            events = conn.execute(sa.select(db.audit).where(db.audit.c.case_id == case_id)
                                  .order_by(db.audit.c.id)).mappings().all()
            done = conn.execute(sa.select(db.actions).where(
                db.actions.c.case_id == case_id)).mappings().all()
        return dict(row, audit=[dict(e) for e in events], actions=[dict(a) for a in done])

    def list(self, limit: int = 50) -> list[dict]:
        with self.engine.connect() as conn:
            rows = conn.execute(sa.select(db.cases).order_by(db.cases.c.created_at.desc())
                                .limit(limit)).mappings().all()
        return [dict(r) for r in rows]

    @staticmethod
    def _config(case_id: str) -> dict:
        return {"configurable": {"thread_id": case_id}}
