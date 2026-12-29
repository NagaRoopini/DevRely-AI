"""Local operator password recovery. Run inside the already configured backend."""
from getpass import getpass
from sqlalchemy import select
from sqlalchemy.orm import Session
from .account_data import ensure_account
from .database import engine
from .models import User
from .security import hash_password


def main():
    email = input("Account email: ").strip()
    with Session(bind=engine) as db:
        user = db.scalar(select(User).where(User.email == email).with_for_update())
        if not user:
            print("Account not found.")
            return 1
        password = getpass("New password: ")
        if len(password) < 8 or len(password.encode("utf-8")) > 72:
            print("Use at least 8 characters and at most 72 UTF-8 bytes.")
            return 1
        if password != getpass("Confirm new password: "):
            print("Passwords did not match.")
            return 1
        account = ensure_account(db, user.id)
        user.password_hash = hash_password(password)
        account.credential_version += 1
        db.commit()
        print("Password updated. Existing sessions invalidated. Sign in again.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
