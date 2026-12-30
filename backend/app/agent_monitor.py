"""Account-scoped model call telemetry and per-operation model selection.

No model prompt, source, key, output or raw exception is retained. Observing a
call is best effort and must never make a running generation fail.
"""
from contextvars import ContextVar
from functools import wraps
import logging
import time
import uuid

from sqlalchemy import Float, ForeignKey, Index, String, select, func
from sqlalchemy.orm import Mapped, Session, mapped_column

from .account_data import effective_model
from .config import settings
from .database import Base, engine

log = logging.getLogger("codepilot.agent_monitor")
_context = ContextVar("codepilot_agent_context", default=None)

ROLES = {
    "manager": ("AI Manager", "Requirements and acceptance criteria"),
    "planner": ("Planner", "Architecture and implementation plan"),
    "architect": ("Architecture", "File selection; templates may bypass AI"),
    "coder": ("Coder", "Source file generation"),
    "validation": ("Static repair", "AI corrections when static checks detect issues"),
    "tester": ("Tester", "Static AI review, not executed tests"),
    "fixer": ("Fixer", "Correction suggestions"),
    "runtime_repair": ("Runtime repair", "AI corrections verified by available sandbox checks"),
}


class AgentCall(Base):
    __tablename__ = "codepilot_agent_calls"
    __table_args__ = (Index("ix_cp_calls_owner_started", "owner_id", "started_at"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    project_id: Mapped[int] = mapped_column()
    role: Mapped[str] = mapped_column(String(32))
    model: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(24))
    started_at: Mapped[float] = mapped_column(Float)
    finished_at: Mapped[float | None] = mapped_column(Float, nullable=True)


def classify(role):
    if role.startswith("Coder Runtime Repair"):
        return "runtime_repair"
    if role.startswith("Coder Repair"):
        return "validation"
    if role.startswith("Coder"):
        return "coder"
    return {"AI Manager": "manager", "Planner": "planner", "Architect": "architect",
            "Tester": "tester", "Fixer": "fixer"}.get(role, "coder")


def agent_session(fn):
    """Background tasks receive project_id and owner_id as their first arguments."""
    @wraps(fn)
    def wrapped(project_id, owner_id, *args, **kwargs):
        model = settings.openai_model
        try:
            with Session(bind=engine) as db:
                model = effective_model(db, owner_id)
        except Exception:
            log.exception("Could not load model preference; using server default")
        token = _context.set((owner_id, project_id, model))
        try:
            return fn(project_id, owner_id, *args, **kwargs)
        finally:
            _context.reset(token)
    return wrapped


def current_model():
    context = _context.get()
    return context[2] if context else settings.openai_model


def _start(role):
    context = _context.get()
    if context is None:
        return None
    owner_id, project_id, model = context
    try:
        call_id = uuid.uuid4().hex
        with Session(bind=engine) as db:
            db.add(AgentCall(id=call_id, owner_id=owner_id, project_id=project_id,
                             role=classify(role), model=model[:200], status="running",
                             started_at=time.time(), finished_at=None))
            db.commit()
        return call_id
    except Exception:
        log.exception("Could not record agent start")
        return None


def _finish(call_id, status):
    if not call_id:
        return
    try:
        with Session(bind=engine) as db:
            row = db.get(AgentCall, call_id)
            if row and row.status == "running":
                row.status = status
                row.finished_at = time.time()
                db.commit()
    except Exception:
        log.exception("Could not record agent result")


def observe_agent(fn):
    @wraps(fn)
    def wrapped(role, *args, **kwargs):
        call_id = _start(role)
        try:
            result = fn(role, *args, **kwargs)
        except BaseException:
            _finish(call_id, "failed")
            raise
        _finish(call_id, "returned")
        return result
    return wrapped


def recover_agent_calls():
    try:
        with Session(bind=engine) as db:
            rows = db.scalars(select(AgentCall).where(AgentCall.status == "running")).all()
            for row in rows:
                row.status = "interrupted"
                row.finished_at = time.time()
            db.commit()
    except Exception:
        log.exception("Could not recover interrupted agent calls")


def agent_stats(db, owner_id):
    rows = db.execute(select(AgentCall.role, AgentCall.status,
        func.count(), func.avg(AgentCall.finished_at - AgentCall.started_at))
        .where(AgentCall.owner_id == owner_id)
        .group_by(AgentCall.role, AgentCall.status)).all()
    agents = []
    for key, (label, description) in ROLES.items():
        counts = {status: int(n) for role, status, n, _ in rows if role == key}
        durations = [(int(n), float(avg)) for role, status, n, avg in rows
                     if role == key and status in ("returned", "failed") and avg is not None]
        ended = sum(n for n, _ in durations)
        agents.append({"id": key, "label": label, "description": description,
                       "running": counts.get("running", 0), "returned": counts.get("returned", 0),
                       "failed": counts.get("failed", 0), "interrupted": counts.get("interrupted", 0),
                       "avg_seconds": round(sum(n * avg for n, avg in durations) / ended, 1) if ended else None})
    latest = db.scalars(select(AgentCall).where(AgentCall.owner_id == owner_id)
              .order_by(AgentCall.started_at.desc()).limit(30)).all()
    return {"agents": agents, "recent": [{
        "id": row.id, "project_id": row.project_id, "role": ROLES.get(row.role, ("Agent", ""))[0],
        "model": row.model, "status": row.status, "started_at": row.started_at,
        "finished_at": row.finished_at
    } for row in latest]}


def current_owner():
    context = _context.get()
    return context[0] if context else None
