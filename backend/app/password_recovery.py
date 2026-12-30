"""One-time password recovery for existing DevRely accounts.

Email delivery uses the Brevo HTTPS transactional API. No password or OTP
is logged, and only a keyed digest of the OTP is stored.
"""
import hashlib
import hmac
import logging
import os
import secrets
import threading
import time
import uuid

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import Boolean, Float, ForeignKey, Integer, String, delete, func, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from .account_data import account_options, ensure_account
from .config import settings
from .database import Base, get_db
from .models import User
from .security import hash_password

logger = logging.getLogger("devrely.password_recovery")
router = APIRouter(prefix="/api/auth", tags=["password recovery"])
OTP_SECONDS = 600
RESEND_SECONDS = 60
MAX_ATTEMPTS = 5
# PostgreSQL serializes admission across workers. The process lock also
# supports the existing single-process local SQLite development setup.
_local_gate = threading.RLock()
INVALID = "Invalid or expired OTP. Request a new code if needed."


class PasswordReset(Base):
    __tablename__ = "devrely_password_reset"
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    challenge_id: Mapped[str] = mapped_column(String(32))
    code_digest: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[float] = mapped_column(Float)
    credential_version: Mapped[int] = mapped_column(Integer)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    consumed: Mapped[bool] = mapped_column(Boolean, default=False)


class RecoveryEvent(Base):
    __tablename__ = "devrely_password_recovery_event"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    kind: Mapped[str] = mapped_column(String(12), index=True)
    email_key: Mapped[str] = mapped_column(String(64), index=True)
    ip_key: Mapped[str] = mapped_column(String(64), index=True)
    created_at: Mapped[float] = mapped_column(Float, index=True)


class RequestCode(BaseModel):
    email: EmailStr = Field(max_length=255)


class ResetPassword(RequestCode):
    challenge_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    otp: str = Field(pattern=r"^[0-9]{6}$")
    new_password: str = Field(min_length=8, max_length=72)


def _digest(purpose: str, value: str) -> str:
    return hmac.new(
        settings.jwt_secret.encode("utf-8"),
        f"devrely-recovery-v1:{purpose}:{value}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def _code_digest(user_id: int, challenge_id: str, otp: str) -> str:
    return _digest("otp", f"{user_id}:{challenge_id}:{otp}")


def _lock_admission(db: Session) -> None:
    if db.get_bind().dialect.name == "postgresql":
        db.execute(select(func.pg_advisory_xact_lock(57318032)))


def _reserve(db: Session, request: Request, email: str, kind: str) -> None:
    """Persist quotas for valid and unknown email addresses alike."""
    now = time.time()
    email_key = _digest("email", email.casefold())
    # Use the ASGI client's address, not a directly supplied HTTP header.
    ip_key = _digest("ip", request.client.host if request.client else "unknown")
    with _local_gate:
        _lock_admission(db)
        db.execute(delete(RecoveryEvent).where(RecoveryEvent.created_at < now - 86400))
        q = select(func.count()).select_from(RecoveryEvent).where(RecoveryEvent.kind == kind)
        recent = q.where(RecoveryEvent.created_at >= now - 900)

        def count(query) -> int:
            return db.scalar(query) or 0

        if kind == "request":
            throttled = (
                count(q.where(RecoveryEvent.created_at >= now - RESEND_SECONDS,
                              RecoveryEvent.email_key == email_key)) >= 1
                or count(recent.where(RecoveryEvent.email_key == email_key)) >= 3
                or count(recent.where(RecoveryEvent.ip_key == ip_key)) >= 10
                or count(recent) >= 30
                or count(q) >= 100
            )
        else:
            throttled = (
                count(recent.where(RecoveryEvent.email_key == email_key)) >= 15
                or count(recent.where(RecoveryEvent.ip_key == ip_key)) >= 40
                or count(recent) >= 120
                or count(q) >= 500
            )
        if throttled:
            db.rollback()
            raise HTTPException(429, "Too many recovery requests. Please wait before trying again.")
        db.add(RecoveryEvent(id=uuid.uuid4().hex, kind=kind, email_key=email_key,
                             ip_key=ip_key, created_at=now))
        db.commit()


def _user_for_update(db: Session, email: str):
    # Match the existing registration/login email semantics exactly.
    return db.scalar(select(User).where(User.email == email).with_for_update())


def _mail_settings() -> tuple[str, str]:
    key = os.getenv("BREVO_API_KEY", "").strip()
    sender = os.getenv("RESET_FROM_EMAIL", "").strip()
    if not key or not sender or settings.jwt_secret == "development-only-change-me":
        raise HTTPException(503, "Password recovery email is not configured. Contact the site owner.")
    return key, sender


def _send_otp(key: str, sender: str, recipient: str, otp: str) -> None:
    """Fixed HTTPS endpoint; no automatic retries, no secret-bearing logs."""
    try:
        with httpx.Client(timeout=12.0, follow_redirects=False, trust_env=False) as client:
            response = client.post(
                "https://api.brevo.com/v3/smtp/email",
                headers={"api-key": key, "accept": "application/json"},
                json={
                    "sender": {"name": "DevRely AI", "email": sender},
                    "to": [{"email": recipient}],
                    "subject": "DevRely AI password reset code",
                    "textContent": (
                        f"Your DevRely AI password reset OTP is: {otp}\n\n"
                        "This code expires in 10 minutes and can be used once. "
                        "Do not share it with anyone. If you did not request "
                        "a password reset, you can ignore this email."
                    ),
                },
            )
        if response.status_code != 201:
            logger.warning("Recovery email rejected by Brevo (HTTP %s)", response.status_code)
            raise HTTPException(503, "Unable to send OTP. Please try again later.")
        # Brevo acknowledges the message, but inbox delivery is asynchronous.
        if not response.json().get("messageId"):
            raise ValueError("Missing email confirmation")
    except (httpx.HTTPError, ValueError, AttributeError) as exc:
        logger.warning("Recovery email request failed (%s)", type(exc).__name__)
        raise HTTPException(503, "Unable to send OTP. Please try again later.") from None


@router.post("/forgot-password")
def request_password_reset(data: RequestCode, request: Request, db: Session = Depends(get_db)):
    email = str(data.email)
    _reserve(db, request, email, "request")
    with _local_gate:
        user = _user_for_update(db, email)
        if user is None:
            raise HTTPException(404, "Email is not registered. Please create an account first.")
        account = account_options(db, user.id)
        if account and account.disabled:
            raise HTTPException(403, "Account access is disabled. Contact the site owner.")
        key, sender = _mail_settings()
        user_id, recipient = user.id, user.email
        challenge_id = uuid.uuid4().hex
        otp = f"{secrets.randbelow(1_000_000):06d}"
        row = db.get(PasswordReset, user_id)
        if row is None:
            row = PasswordReset(user_id=user_id)
            db.add(row)
        row.challenge_id = challenge_id
        row.code_digest = _code_digest(user_id, challenge_id, otp)
        row.expires_at = time.time() + OTP_SECONDS
        row.credential_version = account.credential_version if account else 0
        row.attempts = 0
        row.consumed = False
        db.commit()

    try:
        _send_otp(key, sender, recipient, otp)
    except HTTPException:
        # A transport timeout could still lead to delivery. Retire only this
        # exact challenge, never a more recent resend.
        with _local_gate:
            _user_for_update(db, email)
            row = db.get(PasswordReset, user_id)
            if row and row.challenge_id == challenge_id:
                row.consumed = True
                row.code_digest = ""
            db.commit()
        raise
    return {"message": "OTP sent to your registered email.",
            "challenge_id": challenge_id,
            "expires_in": OTP_SECONDS, "resend_after": RESEND_SECONDS}


@router.post("/reset-password")
def reset_password(data: ResetPassword, request: Request, db: Session = Depends(get_db)):
    email = str(data.email)
    if len(data.new_password.encode("utf-8")) > 72:
        raise HTTPException(400, "Password must be at most 72 UTF-8 bytes.")
    _reserve(db, request, email, "verify")

    with _local_gate:
        user = _user_for_update(db, email)
        if user is None:
            raise HTTPException(400, INVALID)
        account = account_options(db, user.id)
        row = db.get(PasswordReset, user.id)
        version = account.credential_version if account else 0
        if (
            (account and account.disabled) or row is None or row.consumed
            or row.expires_at <= time.time() or row.attempts >= MAX_ATTEMPTS
            or row.challenge_id != data.challenge_id or row.credential_version != version
        ):
            raise HTTPException(400, INVALID)
        candidate = _code_digest(user.id, row.challenge_id, data.otp)
        if not hmac.compare_digest(row.code_digest, candidate):
            row.attempts += 1
            if row.attempts >= MAX_ATTEMPTS:
                row.consumed = True
                row.code_digest = ""
            db.commit()
            raise HTTPException(400, "Incorrect OTP." if row.attempts < MAX_ATTEMPTS
                                else "Too many incorrect OTP attempts. Request a new code.")
        user.password_hash = hash_password(data.new_password)
        ensure_account(db, user.id).credential_version = version + 1
        row.consumed = True
        row.code_digest = ""
        db.commit()
    return {"message": "Password reset successful. Sign in with your new password."}


def register_password_recovery_routes(app):
    app.include_router(router)
