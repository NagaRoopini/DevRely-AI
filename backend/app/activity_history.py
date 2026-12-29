"""Persistent, owner-scoped activity and operation history.

Logs metadata only. Generated source, prompts, credentials, preview tokens, and
raw exception messages are not returned or copied into event descriptions.
"""
import json
import logging
import re
import threading
import time
import uuid
from pathlib import Path

from fastapi import Depends, Query
from sqlalchemy import Float, ForeignKey, Index, String, Text, func, or_, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from .database import Base, engine, get_db
from .models import Project, User
from .security import current_user

log = logging.getLogger("codepilot.history")
lock = threading.RLock()
ACTIVE = {"queued", "running", "starting", "ready", "stopping"}
KINDS = {
    "generation": "AI workflow",
    "static_repair": "Static test & fix",
    "runtime_repair": "Runtime repair",
    "sandbox": "Sandbox test",
    "preview": "Live preview",
    "project": "Project",
}


class OperationRecord(Base):
    __tablename__ = "codepilot_operations"
    __table_args__ = (Index("ix_cp_operations_owner_started", "owner_id", "started_at"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    # Preserve the historical label if the project is deleted; never expose another owner's data.
    project_id: Mapped[int] = mapped_column()
    project_name: Mapped[str] = mapped_column(String(160))
    kind: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(24))
    started_at: Mapped[float] = mapped_column(Float)
    finished_at: Mapped[float | None] = mapped_column(Float, nullable=True)
    detail: Mapped[str] = mapped_column(String(300), default="")
    progress_json: Mapped[str] = mapped_column(Text, default="{}")
    # Internal lookup identifier; never sent to the browser.
    worker_ref: Mapped[str | None] = mapped_column(String(64), nullable=True)


class ActivityEvent(Base):
    __tablename__ = "codepilot_activity_events"
    __table_args__ = (Index("ix_cp_events_owner_time", "owner_id", "created_at"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    project_id: Mapped[int] = mapped_column()
    project_name: Mapped[str] = mapped_column(String(160))
    operation_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    kind: Mapped[str] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(24))
    detail: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[float] = mapped_column(Float)


def _add_event(db, owner_id, project_id, project_name, kind, title, status,
               detail="", operation_id=None, at=None):
    db.add(ActivityEvent(
        id=uuid.uuid4().hex, owner_id=owner_id, project_id=project_id,
        project_name=project_name[:160], kind=kind, title=title[:120], status=status,
        detail=detail[:300], operation_id=operation_id, created_at=at or time.time(),
    ))


def record_action(project_id, owner_id, project_name, title, detail=""):
    try:
        with lock, Session(bind=engine) as db:
            _add_event(db, owner_id, project_id, project_name, "project", title,
                       "completed", detail)
            db.commit()
    except Exception:
        log.exception("Could not record project activity")


def _event_for(db, row, title, status, detail="", at=None):
    _add_event(db, row.owner_id, row.project_id, row.project_name, row.kind,
               title, status, detail, row.id, at)


def begin_operation(project_id, owner_id, project_name, kind, status="running",
                    worker_ref=None):
    """Best-effort telemetry; logging failures must not stop the actual operation."""
    record_id = uuid.uuid4().hex
    try:
        with lock, Session(bind=engine) as db:
            title = KINDS[kind]
            row = OperationRecord(
                id=record_id, owner_id=owner_id, project_id=project_id,
                project_name=project_name[:160], kind=kind, status=status,
                started_at=time.time(), finished_at=None,
                detail=f"{title} requested", progress_json="{}", worker_ref=worker_ref,
            )
            db.add(row)
            _event_for(db, row, f"{title} started", status, row.detail)
            db.commit()
        return record_id
    except Exception:
        log.exception("Could not start operation history record")
        return None


def finish_operation(record_id, status, detail, progress=None):
    if not record_id:
        return
    try:
        with lock, Session(bind=engine) as db:
            row = db.get(OperationRecord, record_id)
            if not row or row.status not in ACTIVE:
                return
            row.status = status
            row.finished_at = time.time()
            row.detail = detail[:300]
            if progress is not None:
                row.progress_json = json.dumps(progress)
            _event_for(db, row, f"{KINDS[row.kind]} {status}", status, row.detail)
            db.commit()
    except Exception:
        log.exception("Could not finish operation history record")


def _number(value):
    try:
        return max(0, min(10000, int(value or 0)))
    except (TypeError, ValueError):
        return 0


def _safe_progress(snapshot):
    """Copy only bounded metadata from the live progress tracker."""
    stages = [
        {"id": str(s.get("id", ""))[:40],
         "label": str(s.get("label", ""))[:80],
         "status": str(s.get("status", ""))[:24]}
        for s in snapshot.get("stages", [])[:20]
    ]
    return {
        "stage": str(snapshot.get("stage") or "")[:40],
        "steps_completed": _number(snapshot.get("steps_completed")),
        "total_steps": _number(snapshot.get("total_steps")),
        "files_completed": _number(snapshot.get("files_completed")),
        "total_files": _number(snapshot.get("total_files")),
        "attempt": _number(snapshot.get("attempt")),
        "stages": stages,
    }


def update_generation(record_id, snapshot):
    if not record_id:
        return
    summary = _safe_progress(snapshot)
    status = snapshot.get("status", "running")
    if status not in {"running", "completed", "failed"}:
        return
    stage = next((s["label"] for s in summary["stages"]
                  if s["id"] == summary["stage"]), "")
    if status == "completed":
        return finish_operation(record_id, "completed", "Generated source saved successfully", summary)
    if status == "failed":
        return finish_operation(record_id, "failed",
                                f"Workflow failed{(' during ' + stage) if stage else ''}", summary)
    try:
        with lock, Session(bind=engine) as db:
            row = db.get(OperationRecord, record_id)
            if not row or row.status != "running":
                return
            old = json.loads(row.progress_json or "{}")
            # Only transitions, retries, and committed file counts create activity events.
            if old == summary:
                return
            row.progress_json = json.dumps(summary)
            if summary["files_completed"] != old.get("files_completed", 0):
                detail = f"{summary['files_completed']} of {summary['total_files']} source files saved"
            elif stage:
                detail = f"{stage} working"
                if summary["attempt"] > 1:
                    detail += f" (attempt {summary['attempt']})"
            else:
                detail = f"{summary['steps_completed']} of {summary['total_steps']} stages processed"
            row.detail = detail
            _event_for(db, row, "Workflow progress", "running", detail)
            db.commit()
    except Exception:
        log.exception("Could not persist workflow progress")


def recover_interrupted():
    """Backend-hosted tasks cannot resume automatically after a server restart."""
    try:
        with lock, Session(bind=engine) as db:
            records = db.scalars(select(OperationRecord).where(
                OperationRecord.status == "running",
                OperationRecord.kind.in_(["generation", "static_repair", "runtime_repair"]),
            )).all()
            for row in records:
                row.status = "interrupted"
                row.finished_at = time.time()
                row.detail = "Interrupted by backend restart"
                _event_for(db, row, f"{KINDS[row.kind]} interrupted", row.status, row.detail)
            db.commit()
    except Exception:
        log.exception("Could not recover interrupted history")


def _read_state(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _external_state(kind, worker_ref, started_at, now=None, sandbox_root=None, preview_root=None):
    """Reconcile worker result files without launching jobs or modifying worker state."""
    now = time.time() if now is None else now
    if kind == "sandbox" and re.fullmatch(r"[a-f0-9]{32}", worker_ref or ""):
        root = sandbox_root or Path("/sandbox-jobs")
        result = root / f"result-{worker_ref}.json"
        request = root / f"job-{worker_ref}.json"
        if result.exists():
            obj = _read_state(result)
            status = obj.get("status")
            if status not in {"passed", "failed", "error", "no_tests"}:
                status = "error"
            report = obj.get("report") or {}
            counts = {k: _number(report.get(k)) for k in ("total", "passed", "failed")}
            detail = (f"{counts['passed']} of {counts['total']} checks passed"
                      if counts["total"] else "Sandbox finished without recorded checks")
            if status == "error":
                detail = "Sandbox worker reported an error"
            return status, detail, counts, min(now, max(started_at, result.stat().st_mtime))
        if now - started_at > 300 or not request.exists():
            return "error", "Sandbox request expired or is unavailable", {}, now
        if (root / f"started-{worker_ref}").exists():
            return "running", "Sandbox checks running", {}, None
        return "queued", "Waiting for sandbox worker", {}, None
    if kind == "preview" and re.fullmatch(r"[a-f0-9]{48}", worker_ref or ""):
        root = preview_root or Path("/preview-jobs")
        state = root / f"state-{worker_ref}.json"
        stop = root / f"stop-{worker_ref}"
        status = _read_state(state).get("status") if state.exists() else "queued"
        if status in ACTIVE and now >= started_at + 900:
            status = "expired"
        elif status in ACTIVE and stop.exists():
            status = "stopping"
        if status not in ACTIVE | {"stopped", "expired", "error"}:
            status = "error"
        details = {
            "queued": "Waiting for preview worker",
            "starting": "Building preview",
            "ready": "Application preview ready",
            "stopping": "Stopping preview",
            "stopped": "Preview stopped",
            "expired": "Preview expired",
            "error": "Preview runtime reported an error",
        }
        at = (min(now, max(started_at, state.stat().st_mtime))
              if state.exists() and status in {"stopped", "error"} else now)
        return status, details[status], {}, at if status not in ACTIVE else None
    return "error", "Worker reference is unavailable", {}, now


def reconcile_external(owner_id):
    # Result files are trusted application metadata only; no generated source is executed.
    try:
        with lock, Session(bind=engine) as db:
            rows = db.scalars(select(OperationRecord).where(
                OperationRecord.owner_id == owner_id,
                OperationRecord.kind.in_(["sandbox", "preview"]),
                OperationRecord.status.in_(ACTIVE),
            ).limit(200)).all()
            for row in rows:
                try:
                    status, detail, progress, finished = _external_state(
                        row.kind, row.worker_ref, row.started_at)
                except (OSError, ValueError, TypeError, AttributeError):
                    continue  # A worker may be writing/replacing its state; retry on next poll.
                if status == row.status and detail == row.detail:
                    continue
                status_changed = status != row.status
                row.status = status
                row.detail = detail
                row.progress_json = json.dumps(progress)
                row.finished_at = finished
                if status_changed:
                    _event_for(db, row, f"{KINDS[row.kind]} {status}", status, detail,
                               finished)
            db.commit()
    except Exception:
        log.exception("Could not reconcile sandbox or preview history")


def _owned_ids(db, owner_id):
    return set(db.scalars(select(Project.id).where(Project.owner_id == owner_id)).all())


def _payload(row, own_ids):
    return {
        "id": row.id, "project_id": row.project_id, "project_name": row.project_name,
        "project_available": row.project_id in own_ids,
        "kind": row.kind, "label": KINDS.get(row.kind, row.kind),
        "status": row.status, "detail": row.detail,
    }


def _filters(model, owner_id, kind, status, q):
    filters = [model.owner_id == owner_id]
    if kind != "all":
        filters.append(model.kind == kind)
    if status != "all":
        filters.append(model.status == status)
    if q.strip():
        filters.append(or_(model.project_name.ilike(f"%{q.strip()}%"),
                           model.detail.ilike(f"%{q.strip()}%")))
    return filters


def register_activity_routes(app):
    @app.get("/api/activity")
    def activity(db: Session = Depends(get_db), user: User = Depends(current_user),
                 kind: str = "all", q: str = Query("", max_length=120),
                 offset: int = Query(0, ge=0, le=100000), limit: int = Query(25, ge=1, le=100)):
        reconcile_external(user.id)
        filters = _filters(ActivityEvent, user.id, kind, "all", q)
        own_ids = _owned_ids(db, user.id)
        events = db.scalars(select(ActivityEvent).where(*filters)
                            .order_by(ActivityEvent.created_at.desc(), ActivityEvent.id.desc())
                            .offset(offset).limit(limit)).all()
        total = db.scalar(select(func.count()).select_from(ActivityEvent).where(*filters)) or 0
        last_24h = db.scalar(select(func.count()).select_from(ActivityEvent).where(
            ActivityEvent.owner_id == user.id,
            ActivityEvent.created_at >= time.time() - 86400)) or 0
        active = db.scalar(select(func.count()).select_from(OperationRecord).where(
            OperationRecord.owner_id == user.id, OperationRecord.status.in_(ACTIVE))) or 0
        failures = db.scalar(select(func.count()).select_from(OperationRecord).where(
            OperationRecord.owner_id == user.id,
            OperationRecord.status.in_(["failed", "error", "interrupted"]),
            OperationRecord.finished_at >= time.time() - 86400)) or 0
        return {"items": [{**_payload(e, own_ids), "title": e.title,
                           "created_at": e.created_at, "operation_id": e.operation_id}
                          for e in events],
                "total": total, "stats": {"last_24h": last_24h, "active": active,
                                          "failures": failures}}

    @app.get("/api/history")
    def history(db: Session = Depends(get_db), user: User = Depends(current_user),
                kind: str = "all", status: str = "all", q: str = Query("", max_length=120),
                offset: int = Query(0, ge=0, le=100000), limit: int = Query(25, ge=1, le=100)):
        reconcile_external(user.id)
        filters = _filters(OperationRecord, user.id, kind, status, q)
        own_ids = _owned_ids(db, user.id)
        rows = db.scalars(select(OperationRecord).where(*filters)
                          .order_by(OperationRecord.started_at.desc(), OperationRecord.id.desc())
                          .offset(offset).limit(limit)).all()
        items = [{**_payload(r, own_ids), "started_at": r.started_at,
                  "finished_at": r.finished_at,
                  "progress": json.loads(r.progress_json or "{}")}
                 for r in rows]
        total = db.scalar(select(func.count()).select_from(OperationRecord).where(*filters)) or 0
        prior = db.execute(select(Project.id, Project.name, Project.status).where(
            Project.owner_id == user.id,
            ~Project.id.in_(select(OperationRecord.project_id).where(
                OperationRecord.owner_id == user.id)),
        ).order_by(Project.updated_at.desc()).limit(50)).all()
        return {"items": items, "total": total,
                "prior_projects": [{"id": p.id, "name": p.name, "status": p.status} for p in prior]}
