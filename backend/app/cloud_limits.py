"""Durable admission limits for the shared free/trial accounts."""
import time
import os
import threading
import uuid
from fastapi import HTTPException
from sqlalchemy import Float, String, Integer, select, func
from sqlalchemy.orm import Mapped, Session, mapped_column
from .database import Base, engine

class CloudUse(Base):
    __tablename__ = "devrely_cloud_usage"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    owner_id: Mapped[int] = mapped_column(Integer, index=True)
    kind: Mapped[str] = mapped_column(String(32), index=True)
    created_at: Mapped[float] = mapped_column(Float, index=True)

def db_gate(db):
    # PostgreSQL lock is held only for short admission transactions. SQLite is
    # used solely for local verification with the app's single-process lock.
    if db.get_bind().dialect.name == "postgresql":
        db.execute(select(func.pg_advisory_xact_lock(57318031)))

def consume(db, owner, kind):
    """Caller commits reservation even if remote operation later fails."""
    daily, personal, lifetime = {
        "ai_operation": (6, 3, None),
        "ai_call": (75, 45, None),
        "sandbox": (15, 10, 120),
    }[kind]
    db_gate(db)
    query = select(func.count()).select_from(CloudUse).where(CloudUse.kind == kind)
    since = time.time() - 86400
    day = query.where(CloudUse.created_at >= since)
    if ((db.scalar(day) or 0) >= daily or
        (db.scalar(day.where(CloudUse.owner_id == owner)) or 0) >= personal or
        (lifetime is not None and (db.scalar(query) or 0) >= lifetime)):
        raise HTTPException(429, "Shared free-tier quota reached. Try again tomorrow, or contact the site owner if the trial allocation is exhausted.")
    db.add(CloudUse(id=uuid.uuid4().hex, owner_id=owner, kind=kind, created_at=time.time()))
    db.flush()

def reserve_ai_call(owner):
    with Session(bind=engine) as db:
        consume(db, owner, "ai_call")
        db.commit()

def ai_ready():
    return bool(os.getenv("GROQ_API_KEY"))

def sandbox_ready():
    return bool(os.getenv("DAYTONA_API_KEY")) and os.getenv("DAYTONA_TRIAL_ONLY") == "true"

# Do not hold database transactions during provider throttling.
_pace_lock = threading.Lock()
_recent = []
def pace_ai(estimated_tokens):
    # Conservative estimate for a shared free model. Provider quotas still
    # apply and may differ by account. A call is never silently retried forever.
    with _pace_lock:
        while True:
            now = time.monotonic()
            _recent[:] = [(t,n) for t,n in _recent if t > now - 60]
            if len(_recent) < 8 and sum(n for _,n in _recent) + estimated_tokens <= 7400:
                _recent.append((now, estimated_tokens))
                return
            time.sleep(max(.25, min(5, 60 - (now - _recent[0][0]))))

