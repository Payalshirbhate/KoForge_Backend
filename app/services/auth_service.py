import base64
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import secrets
from difflib import SequenceMatcher

import bcrypt
from fastapi import Depends, Header, HTTPException, status
import jwt
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.user import User


COMMON_PASSWORDS = {
    "password",
    "password123",
    "12345678",
    "123456789",
    "qwerty123",
    "admin123",
    "letmein",
    "welcome123",
}


def verify_password(plain_password: str, stored_hash: str) -> bool:
    """Verify password against Django pbkdf2_sha256 or bcrypt hashes."""
    if not plain_password or not stored_hash:
        return False

    if stored_hash.startswith("pbkdf2_sha256$"):
        parts = stored_hash.split("$", 3)
        if len(parts) != 4:
            return False
        _, iterations_str, salt, expected_b64 = parts
        try:
            iterations = int(iterations_str)
        except ValueError:
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256",
            plain_password.encode("utf-8"),
            salt.encode("utf-8"),
            iterations,
        )
        computed_b64 = base64.b64encode(digest).decode("ascii").strip()
        return hmac.compare_digest(computed_b64, expected_b64)

    if stored_hash.startswith(("$2a$", "$2b$", "$2y$")):
        try:
            return bcrypt.checkpw(
                plain_password.encode("utf-8"),
                stored_hash.encode("utf-8"),
            )
        except ValueError:
            return False

    return False


def hash_password(plain_password: str) -> str:
    """Hash a password using bcrypt."""
    return bcrypt.hashpw(
        plain_password.encode("utf-8"),
        bcrypt.gensalt(rounds=12),
    ).decode("utf-8")


def validate_password_strength(
    password: str,
    user: User | None = None,
) -> list[str]:
    """Validate password complexity similar to Django AUTH_PASSWORD_VALIDATORS."""
    errors: list[str] = []

    if len(password) < 8:
        errors.append("This password is too short. It must contain at least 8 characters.")

    if password.isdigit():
        errors.append("This password is entirely numeric.")

    if password.lower() in COMMON_PASSWORDS:
        errors.append("This password is too common.")

    if user is not None:
        attrs = [
            user.username,
            user.first_name,
            user.last_name,
            user.email.split("@")[0] if user.email else "",
        ]
        for attr in attrs:
            value = (attr or "").strip().lower()
            if len(value) >= 3 and (
                value in password.lower()
                or SequenceMatcher(None, value, password.lower()).quick_ratio() >= 0.7
            ):
                errors.append("The password is too similar to your user information.")
                break

    return errors


def _create_token(user: User, token_type: str, expires_delta: timedelta) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "token_type": token_type,
        "sub": str(user.id),
        "user_id": user.id,
        "username": user.username,
        "is_staff": bool(user.is_staff),
        "is_superuser": bool(user.is_superuser),
        "iat": int(now.timestamp()),
        "exp": int((now + expires_delta).timestamp()),
        "jti": secrets.token_hex(16),
    }
    return jwt.encode(
        payload,
        settings.JWT_SECRET_KEY.get_secret_value(),
        algorithm=settings.JWT_ALGORITHM,
    )


def create_access_token(user: User) -> str:
    return _create_token(
        user,
        "access",
        timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
    )


def create_refresh_token(user: User) -> str:
    return _create_token(
        user,
        "refresh",
        timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
    )


def decode_token(token: str, expected_type: str) -> dict:
    try:
        payload = jwt.decode(
            token,
            settings.JWT_SECRET_KEY.get_secret_value(),
            algorithms=[settings.JWT_ALGORITHM],
        )
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has expired.",
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token.",
        ) from exc

    if payload.get("token_type") != expected_type:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has wrong type.",
        )

    return payload


def _extract_bearer_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    parts = authorization.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authorization header.",
        )
    return parts[1].strip()


def _load_user_from_token(token: str, db: Session) -> User:
    payload = decode_token(token, expected_type="access")
    user_id = payload.get("user_id") or payload.get("sub")
    try:
        uid = int(user_id)
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token subject.",
        ) from exc

    user = db.query(User).filter(User.id == uid).first()
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or inactive.",
        )
    return user


def get_current_user_optional(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> User | None:
    token = _extract_bearer_token(authorization)
    if not token:
        return None
    return _load_user_from_token(token, db)


def get_current_user(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> User:
    token = _extract_bearer_token(authorization)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials were not provided.",
        )
    return _load_user_from_token(token, db)


def is_hr_user(user: User | None) -> bool:
    return bool(user and user.is_active and (user.is_staff or user.is_superuser))


def require_hr_user(current_user: User = Depends(get_current_user)) -> User:
    if not is_hr_user(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="HR access required.",
        )
    return current_user
