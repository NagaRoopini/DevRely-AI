"""Additive account preferences; existing users need no schema migration."""
from sqlalchemy import Boolean, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, Session, mapped_column

from .config import settings
from .database import Base


class AccountSettings(Base):
    __tablename__ = "codepilot_account_settings"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    model: Mapped[str] = mapped_column(String(200), default="")
    credential_version: Mapped[int] = mapped_column(Integer, default=0)
    disabled: Mapped[bool] = mapped_column(Boolean, default=False)


def admin_ids():
    return {int(item.strip()) for item in settings.codepilot_admin_ids.split(",")
            if item.strip().isdigit() and int(item.strip()) > 0}


def allowed_models():
    # Server operator controls availability; users cannot redirect the provider.
    return list(dict.fromkeys([settings.openai_model] + [
        item.strip() for item in settings.codepilot_allowed_models.split(",")
        if item.strip() and len(item.strip()) <= 200
    ]))


def account_options(db: Session, user_id: int):
    row = db.get(AccountSettings, user_id)
    return row


def ensure_account(db: Session, user_id: int):
    # Existing user row is locked by callers performing writes.
    row = account_options(db, user_id)
    if row is None:
        row = AccountSettings(user_id=user_id, model="", credential_version=0, disabled=False)
        db.add(row)
    return row


def effective_model(db: Session, user_id: int):
    row = account_options(db, user_id)
    return row.model if row and row.model in allowed_models() else settings.openai_model
