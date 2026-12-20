from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from typing import Any


class AuthenticationError(ValueError):
    pass


@dataclass(frozen=True)
class Actor:
    user_id: str
    is_admin: bool = False

    @property
    def role(self) -> str:
        return "admin" if self.is_admin else "user"


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    try:
        return base64.urlsafe_b64decode(value + padding)
    except Exception as exc:
        raise AuthenticationError("malformed token encoding") from exc


def _clean_user_id(value: Any) -> str:
    if not isinstance(value, str):
        raise AuthenticationError("token subject is invalid")
    cleaned = "".join(ch for ch in value if ch.isprintable()).strip()
    if not cleaned or len(cleaned) > 200:
        raise AuthenticationError("token subject is invalid")
    return cleaned


def issue_actor_token(
    secret: str,
    user_id: str,
    *,
    is_admin: bool = False,
    ttl_seconds: int = 60,
    now: int | None = None,
) -> str:
    if not secret:
        raise AuthenticationError("service authentication secret is not configured")
    issued_at = int(time.time() if now is None else now)
    payload = {
        "v": 1,
        "aud": "litflow-api",
        "sub": _clean_user_id(user_id),
        "role": "admin" if is_admin else "user",
        "iat": issued_at,
        "exp": issued_at + max(1, min(int(ttl_seconds), 300)),
    }
    encoded_payload = _b64encode(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    signature = hmac.new(secret.encode("utf-8"), encoded_payload.encode("ascii"), hashlib.sha256).digest()
    return f"{encoded_payload}.{_b64encode(signature)}"


def verify_actor_token(
    token: str,
    secret: str,
    *,
    now: int | None = None,
    max_ttl_seconds: int = 300,
) -> Actor:
    if not secret:
        raise AuthenticationError("service authentication secret is not configured")
    try:
        encoded_payload, encoded_signature = token.split(".", 1)
    except ValueError as exc:
        raise AuthenticationError("malformed token") from exc
    try:
        expected = hmac.new(
            secret.encode("utf-8"),
            encoded_payload.encode("ascii"),
            hashlib.sha256,
        ).digest()
    except UnicodeEncodeError as exc:
        raise AuthenticationError("malformed token encoding") from exc
    if not hmac.compare_digest(expected, _b64decode(encoded_signature)):
        raise AuthenticationError("invalid token signature")
    try:
        payload = json.loads(_b64decode(encoded_payload).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AuthenticationError("malformed token payload") from exc
    if not isinstance(payload, dict):
        raise AuthenticationError("malformed token payload")
    current = int(time.time() if now is None else now)
    issued_at = payload.get("iat")
    expires_at = payload.get("exp")
    if (
        payload.get("v") != 1
        or payload.get("aud") != "litflow-api"
        or not isinstance(issued_at, int)
        or not isinstance(expires_at, int)
    ):
        raise AuthenticationError("invalid token claims")
    if issued_at > current + 30 or expires_at <= current:
        raise AuthenticationError("token is not valid at this time")
    if expires_at - issued_at > max_ttl_seconds:
        raise AuthenticationError("token lifetime exceeds policy")
    role = payload.get("role")
    if role not in {"admin", "user"}:
        raise AuthenticationError("invalid token role")
    return Actor(user_id=_clean_user_id(payload.get("sub")), is_admin=role == "admin")


def actor_from_authorization(
    authorization: str | None,
    secret: str,
    *,
    now: int | None = None,
) -> Actor:
    if not authorization:
        raise AuthenticationError("missing bearer token")
    scheme, separator, token = authorization.partition(" ")
    if not separator or scheme.lower() != "bearer" or not token.strip():
        raise AuthenticationError("invalid authorization scheme")
    return verify_actor_token(token.strip(), secret, now=now)
