from __future__ import annotations

import json
import logging
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from .auth import Actor, AuthenticationError, actor_from_authorization

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/wechat", tags=["wechat"])

_SERVICE_SUBJECT = "system:litflow-wechat"
_DEFAULT_BASE_URL = "https://ilinkai.weixin.qq.com"
_VALID_STATUSES = {"connected", "expired", "failed"}


class StoreBindingRequest(BaseModel):
    bot_token: str = Field(min_length=1, max_length=4096)
    ilink_bot_id: str = Field(default="", max_length=256)
    base_url: str = Field(default=_DEFAULT_BASE_URL, max_length=512)


class UpdateBindingStatusRequest(BaseModel):
    status: str = Field(pattern="^(connected|expired|failed)$")
    last_error: str = Field(default="", max_length=500)


class ClaimPeerRequest(BaseModel):
    owner_user_id: str = Field(min_length=1, max_length=200)
    peer_user_id: str = Field(min_length=1, max_length=256)


class WechatBindingRepository:
    """Persist personal WeChat ClawBot credentials with encryption at rest."""

    def __init__(self, database_url: str, credentials_key: str, *, enabled: bool = True) -> None:
        self.database_url = database_url.strip()
        self.enabled = enabled
        self.configured = bool(enabled and self.database_url and len(credentials_key) >= 32)
        self.available = False
        self.last_error = ""
        self._credentials_key = credentials_key

    def connect(self):
        import psycopg

        return psycopg.connect(self.database_url, connect_timeout=3)

    def ensure_schema(self) -> bool:
        if not self.configured:
            return False
        statements = (
            "CREATE EXTENSION IF NOT EXISTS pgcrypto",
            "CREATE SCHEMA IF NOT EXISTS wechat",
            """
            CREATE TABLE IF NOT EXISTS wechat.bindings (
                id UUID PRIMARY KEY,
                owner_user_id TEXT NOT NULL UNIQUE,
                bot_token_ciphertext BYTEA NOT NULL,
                ilink_bot_id TEXT NOT NULL DEFAULT '',
                base_url TEXT NOT NULL DEFAULT 'https://ilinkai.weixin.qq.com',
                status TEXT NOT NULL DEFAULT 'connected',
                peer_user_id TEXT,
                last_error TEXT NOT NULL DEFAULT '',
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                connected_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                last_message_at TIMESTAMPTZ
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_wechat_bindings_status "
            "ON wechat.bindings (status)",
            "CREATE INDEX IF NOT EXISTS idx_wechat_bindings_updated "
            "ON wechat.bindings (updated_at DESC)",
        )
        try:
            with self.connect() as connection, connection.cursor() as cursor:
                for statement in statements:
                    cursor.execute(statement)
            self.available = True
            self.last_error = ""
            return True
        except Exception as exc:
            self.available = False
            self.last_error = type(exc).__name__
            logger.warning("Unable to initialize WeChat binding storage: %s", type(exc).__name__)
            return False

    @staticmethod
    def _credential_payload(owner_user_id: str, bot_token: str) -> str:
        return json.dumps(
            {"owner_user_id": owner_user_id, "bot_token": bot_token},
            ensure_ascii=False,
            separators=(",", ":"),
        )

    @staticmethod
    def _decode_credential(owner_user_id: str, payload_text: str) -> str:
        try:
            payload = json.loads(payload_text)
        except json.JSONDecodeError as exc:
            raise RuntimeError("Unable to decode WeChat credential") from exc
        if not isinstance(payload, dict) or payload.get("owner_user_id") != owner_user_id:
            raise RuntimeError("WeChat credential ownership does not match")
        token = payload.get("bot_token")
        if not isinstance(token, str) or not token:
            raise RuntimeError("WeChat credential is incomplete")
        return token

    @staticmethod
    def _row_to_binding(row: tuple[Any, ...], *, include_token: bool = False) -> dict[str, Any]:
        binding = {
            "id": str(row[0]),
            "owner_user_id": row[1],
            "ilink_bot_id": row[2],
            "base_url": row[3],
            "status": row[4],
            "peer_user_id": row[5],
            "last_error": row[6],
            "created_at": row[7].isoformat() if row[7] else None,
            "updated_at": row[8].isoformat() if row[8] else None,
            "connected_at": row[9].isoformat() if row[9] else None,
            "last_message_at": row[10].isoformat() if row[10] else None,
        }
        if include_token:
            binding["bot_token"] = row[11]
        return binding

    def store_binding(
        self,
        owner_user_id: str,
        *,
        bot_token: str,
        ilink_bot_id: str,
        base_url: str,
    ) -> dict[str, Any]:
        binding_id = str(uuid.uuid4())
        credential_payload = self._credential_payload(owner_user_id, bot_token)
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO wechat.bindings (
                    id, owner_user_id, bot_token_ciphertext, ilink_bot_id,
                    base_url, status, connected_at
                )
                VALUES (
                    %s, %s,
                    pgp_sym_encrypt(%s, %s, 'cipher-algo=aes256'),
                    %s, %s, 'connected', NOW()
                )
                ON CONFLICT (owner_user_id) DO UPDATE SET
                    id = EXCLUDED.id,
                    bot_token_ciphertext = EXCLUDED.bot_token_ciphertext,
                    ilink_bot_id = EXCLUDED.ilink_bot_id,
                    base_url = EXCLUDED.base_url,
                    status = 'connected',
                    peer_user_id = NULL,
                    last_error = '',
                    updated_at = NOW(),
                    connected_at = NOW()
                RETURNING id, owner_user_id, ilink_bot_id, base_url, status,
                          peer_user_id, last_error, created_at, updated_at,
                          connected_at, last_message_at
                """,
                (
                    binding_id,
                    owner_user_id,
                    credential_payload,
                    self._credentials_key,
                    ilink_bot_id,
                    base_url,
                ),
            )
            row = cursor.fetchone()
        return self._row_to_binding(row)

    def get_binding(self, owner_user_id: str) -> dict[str, Any] | None:
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, owner_user_id, ilink_bot_id, base_url, status,
                       peer_user_id, last_error, created_at, updated_at,
                       connected_at, last_message_at
                FROM wechat.bindings
                WHERE owner_user_id = %s
                """,
                (owner_user_id,),
            )
            row = cursor.fetchone()
        return self._row_to_binding(row) if row else None

    def list_active_bindings(self) -> list[dict[str, Any]]:
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, owner_user_id, ilink_bot_id, base_url, status,
                       peer_user_id, last_error, created_at, updated_at,
                       connected_at, last_message_at,
                       pgp_sym_decrypt(bot_token_ciphertext, %s)::text
                FROM wechat.bindings
                WHERE status = 'connected'
                ORDER BY updated_at
                """,
                (self._credentials_key,),
            )
            rows = cursor.fetchall()
        bindings: list[dict[str, Any]] = []
        for row in rows:
            binding = self._row_to_binding(row)
            binding["bot_token"] = self._decode_credential(
                binding["owner_user_id"],
                row[11],
            )
            bindings.append(binding)
        return bindings

    def disconnect(self, owner_user_id: str) -> bool:
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM wechat.bindings WHERE owner_user_id = %s",
                (owner_user_id,),
            )
            return cursor.rowcount > 0

    def update_status(self, binding_id: str, status: str, last_error: str = "") -> bool:
        if status not in _VALID_STATUSES:
            raise ValueError("Invalid WeChat binding status")
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE wechat.bindings
                SET status = %s, last_error = %s, updated_at = NOW()
                WHERE id = %s
                """,
                (status, last_error[:500], binding_id),
            )
            return cursor.rowcount > 0

    def claim_peer(self, binding_id: str, owner_user_id: str, peer_user_id: str) -> bool:
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE wechat.bindings
                SET peer_user_id = COALESCE(peer_user_id, %s),
                    last_message_at = NOW(),
                    updated_at = NOW()
                WHERE id = %s
                  AND owner_user_id = %s
                  AND status = 'connected'
                  AND (peer_user_id IS NULL OR peer_user_id = %s)
                RETURNING peer_user_id
                """,
                (peer_user_id, binding_id, owner_user_id, peer_user_id),
            )
            return cursor.fetchone() is not None

    def public_status(self, owner_user_id: str) -> dict[str, Any]:
        binding = self.get_binding(owner_user_id) if self.available else None
        return {
            "enabled": self.enabled,
            "configured": self.configured and self.available,
            "binding": binding,
        }


def _actor(request: Request) -> Actor:
    settings = request.app.state.settings
    if not settings.auth_secret:
        raise HTTPException(status_code=503, detail="服务认证尚未配置")
    try:
        return actor_from_authorization(
            request.headers.get("authorization"),
            settings.auth_secret,
        )
    except AuthenticationError as exc:
        raise HTTPException(
            status_code=401,
            detail="需要有效的服务身份",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def _require_service(actor: Actor) -> None:
    if not actor.is_admin or actor.user_id != _SERVICE_SUBJECT:
        raise HTTPException(status_code=403, detail="需要微信桥接服务权限")


def _repository(request: Request) -> WechatBindingRepository:
    repository = getattr(request.app.state, "wechat_repo", None)
    if not isinstance(repository, WechatBindingRepository):
        raise HTTPException(status_code=503, detail="微信绑定存储尚未初始化")
    if not repository.available:
        detail = "微信绑定功能尚未启用"
        if repository.enabled and not repository.configured:
            detail = "WECHAT_CREDENTIALS_KEY 尚未配置"
        raise HTTPException(status_code=503, detail=detail)
    return repository


@router.get("/status")
async def get_wechat_status(request: Request) -> dict[str, Any]:
    actor = _actor(request)
    repository: WechatBindingRepository = request.app.state.wechat_repo
    return repository.public_status(actor.user_id)


@router.delete("/binding")
async def disconnect_wechat_binding(request: Request) -> dict[str, bool]:
    actor = _actor(request)
    repository = _repository(request)
    return {"disconnected": repository.disconnect(actor.user_id)}


@router.get("/internal/bindings")
async def list_active_wechat_bindings(request: Request) -> dict[str, Any]:
    actor = _actor(request)
    _require_service(actor)
    repository = _repository(request)
    return {"bindings": repository.list_active_bindings()}


@router.put("/internal/bindings/{owner_user_id}")
async def store_wechat_binding(
    owner_user_id: str,
    body: StoreBindingRequest,
    request: Request,
) -> dict[str, Any]:
    actor = _actor(request)
    _require_service(actor)
    repository = _repository(request)
    return repository.store_binding(
        owner_user_id,
        bot_token=body.bot_token,
        ilink_bot_id=body.ilink_bot_id,
        base_url=body.base_url.rstrip("/") or _DEFAULT_BASE_URL,
    )


@router.post("/internal/bindings/{binding_id}/status")
async def update_wechat_binding_status(
    binding_id: str,
    body: UpdateBindingStatusRequest,
    request: Request,
) -> dict[str, bool]:
    actor = _actor(request)
    _require_service(actor)
    repository = _repository(request)
    return {
        "updated": repository.update_status(
            binding_id,
            body.status,
            body.last_error,
        )
    }


@router.post("/internal/bindings/{binding_id}/claim-peer")
async def claim_wechat_peer(
    binding_id: str,
    body: ClaimPeerRequest,
    request: Request,
) -> dict[str, bool]:
    actor = _actor(request)
    _require_service(actor)
    repository = _repository(request)
    return {
        "allowed": repository.claim_peer(
            binding_id,
            body.owner_user_id,
            body.peer_user_id,
        )
    }
