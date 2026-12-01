"""
Securely reset the password for an existing KoForge HR user without echoing
secrets to the terminal or modifying any other records.

Usage (interactive hidden prompt - recommended):
  .\venv\Scripts\python.exe scripts\reset_hr_password.py --username koforge_hr
"""

from __future__ import annotations

import argparse
import getpass
import os
from pathlib import Path
import sys

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database import SessionLocal
from app.models.user import User
from app.services.auth_service import hash_password, is_hr_user, validate_password_strength


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Reset the password of an existing HR account securely."
    )
    parser.add_argument(
        "--username",
        default="koforge_hr",
        help="Existing HR username (default: koforge_hr).",
    )
    args = parser.parse_args()

    db = SessionLocal()
    try:
        user = db.query(User).filter(User.username == args.username).first()
        if user is None:
            print(f"Error: User '{args.username}' was not found.", file=sys.stderr)
            return 1

        if not is_hr_user(user):
            print(
                f"Error: User '{args.username}' is not an active HR account.",
                file=sys.stderr,
            )
            return 1

        new_password = os.getenv("HR_NEW_PASSWORD")
        if not new_password:
            new_password = getpass.getpass(f"New password for {user.username}: ")
            confirm = getpass.getpass("Confirm new password: ")
            if new_password != confirm:
                print("Error: Passwords do not match.", file=sys.stderr)
                return 1

        errors = validate_password_strength(new_password, user=user)
        if errors:
            print("Password validation failed:", "; ".join(errors), file=sys.stderr)
            return 1

        user.password_hash = hash_password(new_password)
        db.commit()
        print(f"Password updated successfully for HR account '{user.username}'.")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
