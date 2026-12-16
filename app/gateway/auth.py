"""Password hashing (Argon2id) and JWT access/refresh tokens."""
import asyncio
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .. import users
from ..config import settings

ALG = "HS256"
_ph = PasswordHasher()
_DUMMY_HASH = _ph.hash("timing-equalizer")   # verified when the email is unknown, to hide which emails exist
_bearer = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _ph.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def _encode(user: dict, kind: str, ttl: timedelta) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode({"sub": str(user["id"]), "role": user["role"], "type": kind,
                       "iat": now, "exp": now + ttl}, settings.jwt_secret, algorithm=ALG)


def issue_tokens(user: dict) -> dict:
    return {"access_token": _encode(user, "access", timedelta(minutes=settings.access_token_minutes)),
            "refresh_token": _encode(user, "refresh", timedelta(days=settings.refresh_token_days)),
            "token_type": "bearer", "user": user}


def user_from_token(token: str, kind: str = "access") -> dict:
    """Validates signature, expiry, and token type; loads the user. Raises jwt.InvalidTokenError."""
    payload = jwt.decode(token, settings.jwt_secret, algorithms=[ALG], options={"require": ["exp", "sub"]})
    if payload.get("type") != kind:
        raise jwt.InvalidTokenError("wrong token type")
    user = users.by_id(int(payload["sub"]))
    if not user:
        raise jwt.InvalidTokenError("user no longer exists")
    return user


def check_login(email: str, password: str) -> dict | None:
    row = users.by_email(email)
    ok = verify_password(password, row["password_hash"] if row else _DUMMY_HASH)
    if not row or not ok:
        return None
    return {k: row[k] for k in ("id", "email", "full_name", "phone", "role")}


async def current_user(creds: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> dict:
    unauth = {"WWW-Authenticate": "Bearer"}
    if not creds:
        raise HTTPException(401, "Not authenticated", headers=unauth)
    try:
        return await asyncio.to_thread(user_from_token, creds.credentials)
    except (jwt.InvalidTokenError, ValueError):
        raise HTTPException(401, "Invalid or expired token", headers=unauth)


async def require_admin(user: dict = Depends(current_user)) -> dict:
    if user["role"] != "admin":
        raise HTTPException(403, "Admin access required")
    return user
