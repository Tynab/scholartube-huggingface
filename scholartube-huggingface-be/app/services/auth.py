from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from typing import Any

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.models.learning import User

# OWASP (2023) recommends at least 600,000 iterations for PBKDF2-HMAC-SHA256.
PBKDF2_ITERATIONS = 600_000
HASH_ALGORITHM = "pbkdf2_sha256"

# Verified when the email is unknown, so a failed login costs the same time either way.
DUMMY_PASSWORD_HASH = f"{HASH_ALGORITHM}${PBKDF2_ITERATIONS}$c2Nob2xhcnR1YmUtZHVtbXk$" + "A" * 43

bearer_scheme = HTTPBearer(auto_error=False, description="Access token from /api/auth/login")


def hash_password(password: str, *, salt: bytes | None = None, iterations: int = PBKDF2_ITERATIONS) -> str:
    salt_bytes = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_bytes, iterations)
    return f"{HASH_ALGORITHM}${iterations}${_b64encode(salt_bytes)}${_b64encode(digest)}"


def verify_password(password: str, password_hash: str | None) -> bool:
    parsed = _parse_hash(password_hash)
    if not parsed:
        return False
    iterations, salt, expected = parsed
    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(actual, expected)


def password_needs_rehash(password_hash: str | None) -> bool:
    parsed = _parse_hash(password_hash)
    return parsed is None or parsed[0] < PBKDF2_ITERATIONS


def create_access_token(user: User, settings: Settings | None = None) -> str:
    resolved_settings = settings or get_settings()
    now = int(time.time())
    payload = {
        "sub": user.id,
        "role": user.role,
        "ver": int(getattr(user, "token_version", 0) or 0),
        "iat": now,
        "exp": now + resolved_settings.access_token_expire_minutes * 60,
    }
    payload_segment = _b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signature = _sign(payload_segment, resolved_settings.secret_key)
    return f"{payload_segment}.{signature}"


def decode_access_token(token: str, settings: Settings | None = None) -> dict[str, Any]:
    resolved_settings = settings or get_settings()
    try:
        payload_segment, signature = token.split(".", 1)
    except ValueError as exc:
        raise _unauthorized("Invalid token.") from exc

    expected_signature = _sign(payload_segment, resolved_settings.secret_key)
    if not hmac.compare_digest(signature, expected_signature):
        raise _unauthorized("Invalid token signature.")

    try:
        payload = json.loads(_b64decode(payload_segment))
    except (json.JSONDecodeError, ValueError) as exc:
        raise _unauthorized("Invalid token payload.") from exc

    if not isinstance(payload, dict) or int(payload.get("exp", 0)) < int(time.time()):
        raise _unauthorized("Token expired.")

    return payload


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _unauthorized("Missing bearer token.")

    payload = decode_access_token(credentials.credentials.strip())
    user = db.get(User, payload.get("sub"))
    if not user:
        raise _unauthorized("User not found.")
    if int(payload.get("ver", 0)) != user.token_version:
        raise _unauthorized("Session has been signed out.")
    return user


def require_roles(*roles: str):
    """Dependency factory: the current user must have one of the given roles."""

    def dependency(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You do not have permission for this action.")
        return current_user

    return dependency


def _parse_hash(password_hash: str | None) -> tuple[int, bytes, bytes] | None:
    if not password_hash:
        return None
    try:
        algorithm, iterations_raw, salt_raw, digest_raw = password_hash.split("$", 3)
        if algorithm != HASH_ALGORITHM:
            return None
        return int(iterations_raw), _b64decode(salt_raw), _b64decode(digest_raw)
    except (ValueError, TypeError):
        return None


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def _sign(payload_segment: str, secret_key: str) -> str:
    signature = hmac.new(secret_key.encode("utf-8"), payload_segment.encode("utf-8"), hashlib.sha256).digest()
    return _b64encode(signature)


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _b64decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)
