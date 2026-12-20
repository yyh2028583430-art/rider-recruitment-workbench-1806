import hashlib
import hmac
import os
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from fastapi import Depends, Header
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .config import settings
from .errors import AppError

_bearer = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    iterations = 120_000
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iterations, salt_hex, hash_hex = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(iterations)
        )
        return hmac.compare_digest(digest.hex(), hash_hex)
    except (ValueError, TypeError):
        return False


def issue_token(employee: dict) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": employee["id"],
        "username": employee["username"],
        "name": employee["name"],
        "employee_no": employee["employee_no"],
        "role": employee["role"],
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.jwt_expire_minutes)).timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def decode_token(token: str) -> dict[str, Any]:
    try:
        return jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
    except jwt.ExpiredSignatureError:
        raise AppError(401, "INVALID_TOKEN", "Token expired")
    except jwt.InvalidTokenError:
        raise AppError(401, "INVALID_TOKEN", "Invalid token")


async def current_employee(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> dict[str, Any]:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AppError(401, "UNAUTHORIZED", "Missing bearer token")
    claims = decode_token(credentials.credentials)
    return {
        "id": claims.get("sub"),
        "username": claims.get("username"),
        "name": claims.get("name"),
        "employee_no": claims.get("employee_no"),
        "role": claims.get("role"),
    }


async def current_session_token(
    x_session_token: str | None = Header(default=None),
) -> str:
    if not x_session_token:
        raise AppError(401, "INVALID_TOKEN", "Missing X-Session-Token")
    return x_session_token


def webhook_signature(secret: str, timestamp: int, raw_body: bytes) -> str:
    mac = hmac.new(
        secret.encode("utf-8"),
        str(timestamp).encode("ascii") + b"." + raw_body,
        hashlib.sha256,
    )
    return "sha256=" + mac.hexdigest()


def now_ts() -> int:
    return int(time.time())
