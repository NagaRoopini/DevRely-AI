"""Authenticated, owner-scoped project and account removal for the cloud app."""
import logging
import time
import uuid

from fastapi import BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from .account_data import AccountSettings, admin_ids
from .activity_history import ActivityEvent, OperationRecord
from .agent_monitor import AgentCall
from .cloud_executor import TTL_MINUTES, delete_by_id
from .cloud_jobs import CloudJob, busy_cloud
from .cloud_limits import CloudUse, db_gate
from .cloud_preview import revoke
from .database import get_db
from .models import Project, User
from .password_recovery import PasswordReset
from .security import current_user, verify_password

log = logging.getLogger("devrely.deletion")


class DeleteAccountIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=72)
    confirmation: str = Field(min_length=6, max_length=6)


def _lock_user(db: Session, owner_id: int):
    row = db.scalar(select(User).where(User.id == owner_id)
                    .with_for_update().execution_options(populate_existing=True))
    if not row:
        raise HTTPException(401, "Account no longer exists. Sign in again.")
    return row


def _assert_idle(db, projects, runs):
    for project in projects:
        if project.status == "running" or runs.get(project.id, {}).get("status") == "running":
            raise HTTPException(409, "Wait for the running AI workflow to finish before deleting.")
        if busy_cloud(db, project):
            raise HTTPException(409, "Stop the active preview or wait for sandbox testing or repair to finish before deleting.")


def _purge_project_data(db: Session, owner_id: int, project_id: int | None = None):
    """Delete source-related records in one transaction; capture remote cleanup IDs."""
    def owned(model):
        conditions = [model.owner_id == owner_id]
        if project_id is not None:
            conditions.append(model.project_id == project_id)
        return conditions

    jobs = db.scalars(select(CloudJob).where(*owned(CloudJob))).all()
    job_ids = [job.id for job in jobs]
    # Recently created sandboxes can be alive even if their job expired or
    # became terminal after a service restart. Older sandboxes have provider TTL.
    cutoff = time.time() - TTL_MINUTES * 60 - 180
    sandbox_ids = list(dict.fromkeys(
        job.sandbox_id for job in jobs if job.sandbox_id and job.created_at >= cutoff
    ))
    for model in (CloudJob, ActivityEvent, OperationRecord, AgentCall):
        db.execute(delete(model).where(*owned(model)))
    return job_ids, sandbox_ids


def _cleanup_remote(sandbox_ids):
    for sandbox_id in sandbox_ids:
        try:
            delete_by_id(sandbox_id)
        except Exception as exc:
            # The proxy grants are already revoked and DB rows gone.
            # Provider-enforced TTL protects against an unavailable cleanup API.
            log.warning("Sandbox cleanup after deletion was not confirmed (%s)", type(exc).__name__)


def _schedule_cleanup(background, job_ids, sandbox_ids):
    for job_id in job_ids:
        revoke(job_id)
    if sandbox_ids:
        background.add_task(_cleanup_remote, sandbox_ids)


def delete_owned_project(project_id, background, db, user, run_lock, runs):
    owner_id = user.id
    with run_lock:
        db_gate(db)
        _lock_user(db, owner_id)
        project = db.scalar(select(Project).where(Project.id == project_id,
                                                  Project.owner_id == owner_id)
                            .with_for_update().execution_options(populate_existing=True))
        if not project:
            raise HTTPException(404, "Project not found")
        _assert_idle(db, [project], runs)
        job_ids, sandbox_ids = _purge_project_data(db, owner_id, project_id)
        db.delete(project)
        db.commit()
        runs.pop(project_id, None)
        _schedule_cleanup(background, job_ids, sandbox_ids)
    return {"deleted": True}


def register_deletion_routes(app, run_lock, runs):
    @app.post("/api/auth/delete-account")
    def delete_account(data: DeleteAccountIn, background: BackgroundTasks,
                       db: Session = Depends(get_db), user: User = Depends(current_user)):
        if data.confirmation != "DELETE":
            raise HTTPException(400, "Type DELETE to confirm account deletion.")
        if len(data.current_password.encode("utf-8")) > 72:
            raise HTTPException(400, "Current password is incorrect.")
        owner_id = user.id
        if owner_id in admin_ids():
            raise HTTPException(403, "Administrator accounts are protected from self-deletion. Contact the site owner.")

        with run_lock:
            db_gate(db)
            locked = _lock_user(db, owner_id)
            # Per-account password attempt limit in addition to the existing
            # /api/auth middleware limit. Reservations do not contain passwords.
            now = time.time()
            attempts = db.scalar(select(func.count()).select_from(CloudUse).where(
                CloudUse.owner_id == owner_id,
                CloudUse.kind == "account_delete_attempt",
                CloudUse.created_at >= now - 900,
            )) or 0
            if attempts >= 5:
                raise HTTPException(429, "Too many deletion attempts. Wait 15 minutes and try again.")
            if not verify_password(data.current_password, locked.password_hash):
                db.add(CloudUse(id=uuid.uuid4().hex, owner_id=owner_id,
                                kind="account_delete_attempt", created_at=now))
                db.commit()
                raise HTTPException(400, "Current password is incorrect.")

            projects = db.scalars(select(Project).where(Project.owner_id == owner_id)
                                   .with_for_update().execution_options(populate_existing=True)).all()
            _assert_idle(db, projects, runs)
            project_ids = [p.id for p in projects]
            # Purge account-scoped history and orphan records, including jobs
            # for projects removed by previous versions.
            job_ids, sandbox_ids = _purge_project_data(db, owner_id)
            db.execute(delete(PasswordReset).where(PasswordReset.user_id == owner_id))
            db.execute(delete(AccountSettings).where(AccountSettings.user_id == owner_id))
            # Preserve deployment-wide provider quota totals, but unlink the
            # deleted identity. Recovery anti-abuse digests expire separately.
            db.execute(delete(CloudUse).where(CloudUse.owner_id == owner_id,
                                              CloudUse.kind == "account_delete_attempt"))
            db.execute(update(CloudUse).where(CloudUse.owner_id == owner_id)
                       .values(owner_id=0))
            db.delete(locked)  # SQLAlchemy relationship cascades saved projects.
            db.commit()
            for project_id in project_ids:
                runs.pop(project_id, None)
            _schedule_cleanup(background, job_ids, sandbox_ids)
        return {"deleted": True}
