"""Authenticated account, agent management and opt-in administration routes."""
from fastapi import Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select, func, or_
from sqlalchemy.orm import Session
from openai import OpenAI

from .account_data import AccountSettings, account_options, ensure_account, admin_ids, allowed_models, effective_model
from .activity_history import OperationRecord, ACTIVE
from .agent_monitor import AgentCall, agent_stats
from .config import settings
from .database import get_db
from .models import User, Project
from .security import current_user, verify_password, hash_password, make_token
from .sandbox_jobs import worker_online as sandbox_online
from .preview_jobs import worker_online as preview_online


class NameUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class PasswordUpdate(BaseModel):
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=8, max_length=72)


class ModelUpdate(BaseModel):
    model: str = Field(max_length=200)


class AccessUpdate(BaseModel):
    disabled: bool


def lock_user(db, user_id):
    user = db.scalar(select(User).where(User.id == user_id)
                     .with_for_update().execution_options(populate_existing=True))
    if not user:
        raise HTTPException(404, "Account not found")
    return user


def require_admin(user: User = Depends(current_user)):
    if user.id not in admin_ids():
        raise HTTPException(403, "Administrator access required")
    return user


def password_check(password):
    if not 8 <= len(password) or len(password.encode("utf-8")) > 72:
        raise HTTPException(400, "Use at least 8 characters and at most 72 UTF-8 bytes")


def profile_payload(db, user):
    return {
        "id": user.id, "name": user.name, "email": user.email,
        "created_at": user.created_at, "is_admin": user.id in admin_ids(),
        "projects": db.scalar(select(func.count()).select_from(Project)
                             .where(Project.owner_id == user.id)) or 0,
    }


def preferences(db, user):
    return {
        "model": effective_model(db, user.id),
        "default_model": settings.openai_model,
        "allowed_models": allowed_models(),
        "provider_configured": bool(settings.openai_api_key),
        "provider": "OpenAI-compatible server" if settings.openai_base_url else "OpenAI",
    }


def register_account_routes(app):
    @app.get("/api/account/profile")
    def profile(db: Session = Depends(get_db), user: User = Depends(current_user)):
        return profile_payload(db, user)

    @app.patch("/api/account/profile")
    def edit_profile(data: NameUpdate, db: Session = Depends(get_db), user: User = Depends(current_user)):
        user = lock_user(db, user.id)
        name = data.name.strip()
        if not name:
            raise HTTPException(400, "Name cannot be blank")
        user.name = name
        db.commit()
        db.refresh(user)
        return profile_payload(db, user)

    @app.post("/api/account/password")
    def change_password(data: PasswordUpdate, db: Session = Depends(get_db), user: User = Depends(current_user)):
        user = lock_user(db, user.id)
        if not verify_password(data.current_password, user.password_hash):
            raise HTTPException(400, "Current password is incorrect")
        password_check(data.new_password)
        if verify_password(data.new_password, user.password_hash):
            raise HTTPException(400, "Choose a different password")
        account = ensure_account(db, user.id)
        user.password_hash = hash_password(data.new_password)
        account.credential_version += 1
        version = account.credential_version
        uid = user.id
        db.commit()
        return {"access_token": make_token(uid, version), "token_type": "bearer"}

    @app.get("/api/account/settings")
    def get_settings(db: Session = Depends(get_db), user: User = Depends(current_user)):
        return preferences(db, user)

    @app.put("/api/account/settings")
    def update_settings(data: ModelUpdate, db: Session = Depends(get_db), user: User = Depends(current_user)):
        if data.model not in allowed_models():
            raise HTTPException(400, "Model is not enabled by the server operator")
        lock_user(db, user.id)
        account = ensure_account(db, user.id)
        account.model = data.model if data.model != settings.openai_model else ""
        db.commit()
        return preferences(db, user)

    @app.get("/api/system/status")
    def system_status(user: User = Depends(current_user)):
        return {"api": "online", "provider_configured": bool(settings.openai_api_key),
                "sandbox_online": sandbox_online(), "preview_online": preview_online()}

    def check_provider(db: Session = Depends(get_db), user: User = Depends(current_user)):
        model = effective_model(db, user.id)
        if not settings.openai_api_key:
            return {"status": "not_configured", "model": model}
        try:
            with OpenAI(api_key=settings.openai_api_key, base_url=settings.openai_base_url or None,
                        timeout=6.0, max_retries=0) as client:
                models = client.models.list()
                found = any(item.id == model for item in models.data)
            return {"status": "reachable", "model": model, "model_listed": found}
        except Exception:
            return {"status": "probe_unavailable", "model": model}

    @app.get("/api/agents/metrics")
    def agents(db: Session = Depends(get_db), user: User = Depends(current_user)):
        return {**agent_stats(db, user.id), **preferences(db, user)}

    @app.get("/api/admin/overview")
    def admin_overview(db: Session = Depends(get_db), user: User = Depends(require_admin)):
        def count(model, *filters):
            return db.scalar(select(func.count()).select_from(model).where(*filters)) or 0
        return {
            "users": count(User), "disabled": count(AccountSettings, AccountSettings.disabled.is_(True)),
            "projects": count(Project), "recorded_operations": count(OperationRecord),
            "running_workflows": count(Project, Project.status == "running"),
            "agent_calls": count(AgentCall),
            "failed_calls": count(AgentCall, AgentCall.status == "failed"),
            "sandbox_online": sandbox_online(), "preview_online": preview_online(),
            "provider_configured": bool(settings.openai_api_key),
        }

    @app.get("/api/admin/users")
    def admin_users(db: Session = Depends(get_db), user: User = Depends(require_admin),
                    q: str = Query("", max_length=120), offset: int = Query(0, ge=0),
                    limit: int = Query(25, ge=1, le=100)):
        filters = [or_(User.name.ilike(f"%{q.strip()}%"), User.email.ilike(f"%{q.strip()}%"))] if q.strip() else []
        total = db.scalar(select(func.count()).select_from(User).where(*filters)) or 0
        rows = db.execute(select(User, AccountSettings)
                .outerjoin(AccountSettings, AccountSettings.user_id == User.id)
                .where(*filters).order_by(User.id).offset(offset).limit(limit)).all()
        admins = admin_ids()
        return {"total": total, "items": [{
            "id": u.id, "name": u.name, "email": u.email, "created_at": u.created_at,
            "disabled": bool(account and account.disabled),
            "is_admin": u.id in admins,
        } for u, account in rows]}

    @app.patch("/api/admin/users/{user_id}/access")
    def admin_access(user_id: int, data: AccessUpdate, db: Session = Depends(get_db),
                     user: User = Depends(require_admin)):
        if user_id == user.id or user_id in admin_ids():
            raise HTTPException(400, "Administrator accounts cannot be modified here")
        target = lock_user(db, user_id)
        account = ensure_account(db, target.id)
        if account.disabled != data.disabled:
            account.disabled = data.disabled
            account.credential_version += 1
        db.commit()
        return {"id": user_id, "disabled": data.disabled}
