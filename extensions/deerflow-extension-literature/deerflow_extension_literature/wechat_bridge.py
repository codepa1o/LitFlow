from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import os
import re
import secrets
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import quote

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.channels.commands import is_known_channel_command
from app.channels.manager import ChannelManager
from app.channels.message_bus import (
    InboundMessage,
    InboundMessageType,
    MessageBus,
    cleanup_inbound_files,
)
from app.channels.store import JsonChannelStore
from app.channels.wechat import MessageItemType, WechatChannel
from app.gateway.deps import get_current_user_from_request

from .wechat_batch import WechatInboundBatcher

logger = logging.getLogger(__name__)

_ILINK_BASE_URL = "https://ilinkai.weixin.qq.com"
_ILINK_CHANNEL_VERSION = "3.0.0/litflow-1.0.0"
_ILINK_CLIENT_VERSION = str(3 << 16)
_SERVICE_USER = "system:litflow-wechat"
_SESSION_TTL_SECONDS = 180
_POLL_INTERVAL_SECONDS = 5
_ACTIVE_QR_STATUSES = {"pending", "scanned", "verification_required"}


class WechatBridgeError(Exception):
    def __init__(self, detail: str, status_code: int = 400) -> None:
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code


def _wechat_origin(value: Any) -> str:
    if not isinstance(value, str) or not re.fullmatch(
        r"https://(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]*[a-zA-Z0-9])?\.)+weixin\.qq\.com/?",
        value,
    ):
        raise ValueError("Invalid WeChat API origin")
    return value.rstrip("/")


def _thread_id(binding_id: str, peer_user_id: str) -> str:
    return str(
        uuid.uuid5(
            uuid.NAMESPACE_URL,
            f"https://litflow.local/wechat/{binding_id}/{peer_user_id}",
        )
    )


class WechatApiClient:
    """Use the literature service as the encrypted credential store."""

    def __init__(self, literature_client: Any) -> None:
        self._client = literature_client

    async def status(self, owner_user_id: str) -> dict[str, Any]:
        return await self._client.request(
            "GET",
            "/api/v1/wechat/status",
            user_id=owner_user_id,
        )

    async def disconnect(self, owner_user_id: str) -> bool:
        result = await self._client.request(
            "DELETE",
            "/api/v1/wechat/binding",
            user_id=owner_user_id,
        )
        return bool(result.get("disconnected"))

    async def list_active(self) -> list[dict[str, Any]]:
        result = await self._client.request(
            "GET",
            "/api/v1/wechat/internal/bindings",
            user_id=_SERVICE_USER,
            is_admin=True,
        )
        bindings = result.get("bindings")
        return bindings if isinstance(bindings, list) else []

    async def store_binding(
        self,
        owner_user_id: str,
        *,
        bot_token: str,
        ilink_bot_id: str,
        base_url: str,
    ) -> dict[str, Any]:
        return await self._client.request(
            "PUT",
            f"/api/v1/wechat/internal/bindings/{quote(owner_user_id, safe='')}",
            {
                "bot_token": bot_token,
                "ilink_bot_id": ilink_bot_id,
                "base_url": base_url,
            },
            user_id=_SERVICE_USER,
            is_admin=True,
        )

    async def update_status(
        self,
        binding_id: str,
        status: str,
        last_error: str = "",
    ) -> None:
        await self._client.request(
            "POST",
            f"/api/v1/wechat/internal/bindings/{quote(binding_id, safe='')}/status",
            {"status": status, "last_error": last_error},
            user_id=_SERVICE_USER,
            is_admin=True,
        )

    async def claim_peer(
        self,
        binding_id: str,
        owner_user_id: str,
        peer_user_id: str,
    ) -> bool:
        result = await self._client.request(
            "POST",
            f"/api/v1/wechat/internal/bindings/{quote(binding_id, safe='')}/claim-peer",
            {
                "owner_user_id": owner_user_id,
                "peer_user_id": peer_user_id,
            },
            user_id=_SERVICE_USER,
            is_admin=True,
        )
        return bool(result.get("allowed"))


class PersonalWechatChannel(WechatChannel):
    """One ClawBot account owned by exactly one LitFlow user."""

    def __init__(
        self,
        bus: MessageBus,
        config: Mapping[str, Any],
        *,
        binding: Mapping[str, Any],
        api: WechatApiClient,
    ) -> None:
        super().__init__(bus, dict(config))
        self._binding_id = str(binding["id"])
        self._owner_user_id = str(binding["owner_user_id"])
        self._peer_user_id = (
            str(binding["peer_user_id"])
            if isinstance(binding.get("peer_user_id"), str)
            else None
        )
        self._wechat_api = api
        state_dir = Path(str(config.get("state_dir") or "")).resolve()
        idle_seconds = self._env_seconds(
            "LITFLOW_WECHAT_BATCH_IDLE_SECONDS",
            3.0,
            0.05,
            30.0,
        )
        max_seconds = self._env_seconds(
            "LITFLOW_WECHAT_BATCH_MAX_SECONDS",
            30.0,
            idle_seconds,
            120.0,
        )
        self._batcher = WechatInboundBatcher(
            state_dir,
            self._publish_merged_turn,
            idle_seconds=idle_seconds,
            max_seconds=max_seconds,
        )

    @staticmethod
    def _env_seconds(
        name: str,
        default: float,
        minimum: float,
        maximum: float,
    ) -> float:
        try:
            value = float(os.getenv(name, str(default)))
        except ValueError:
            value = default
        return max(minimum, min(value, maximum))

    async def start(self) -> None:
        await super().start()
        if self.is_running:
            await self._batcher.start()

    async def stop(self) -> None:
        await self._batcher.stop()
        await super().stop()

    async def discard_pending(self) -> None:
        await self._batcher.discard()

    async def _publish_merged_turn(self, message: InboundMessage) -> bool:
        return await super()._publish_inbound_or_drop(message)

    async def _publish_inbound_or_drop(self, message: InboundMessage) -> bool:
        if message.msg_type == InboundMessageType.COMMAND:
            await self._batcher.flush_now(message.chat_id)
            return await super()._publish_inbound_or_drop(message)
        return await self._batcher.add(message)

    def _base_info(self) -> dict[str, str]:
        return {
            "channel_version": self._channel_version,
            "bot_agent": "LitFlow/1.0.0",
        }

    def _load_state(self) -> None:
        if not self._cursor_path or not self._cursor_path.exists():
            return
        try:
            data = json.loads(self._cursor_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            logger.warning("[LitFlow WeChat] failed to read cursor state")
            return
        cursor = data.get("get_updates_buf")
        if isinstance(cursor, str):
            self._get_updates_buf = cursor

    def _save_state(self) -> None:
        if not self._cursor_path:
            return
        try:
            self._cursor_path.parent.mkdir(parents=True, exist_ok=True)
            temp = self._cursor_path.with_suffix(".tmp")
            temp.write_text(
                json.dumps(
                    {"get_updates_buf": self._get_updates_buf},
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            temp.replace(self._cursor_path)
        except OSError:
            logger.warning("[LitFlow WeChat] failed to persist polling cursor")

    def _save_auth_state(self, **kwargs: Any) -> dict[str, Any]:
        # 凭证只保存在 litflow-api 的加密存储中，Gateway 状态目录不落 bot_token。
        del kwargs
        return {}

    async def _persist_expired_auth(self) -> None:
        self._bot_token = ""
        self._get_updates_buf = ""
        self._running = False
        try:
            await self._wechat_api.update_status(
                self._binding_id,
                "expired",
                "微信 ClawBot 会话已失效，请重新扫码绑定",
            )
        except Exception:
            logger.warning("[LitFlow WeChat] failed to mark binding as expired")

    async def _handle_update(self, raw_message: Any) -> None:
        if not isinstance(raw_message, dict):
            return
        if raw_message.get("message_type") != 1:
            return
        chat_id = str(
            raw_message.get("from_user_id")
            or raw_message.get("ilink_user_id")
            or ""
        ).strip()
        if not chat_id or not self._check_user(chat_id):
            return
        text = self._extract_text(raw_message)
        context_token = str(raw_message.get("context_token") or "").strip()
        item_list = raw_message.get("item_list")
        expected_files = 0
        if isinstance(item_list, list):
            expected_files = sum(
                1
                for item in item_list
                if isinstance(item, Mapping)
                and item.get("type")
                in {int(MessageItemType.IMAGE), int(MessageItemType.FILE)}
            )
        files = await self._extract_inbound_files(raw_message)
        failed_files = max(0, expected_files - len(files))
        if failed_files:
            logger.warning(
                "[LitFlow WeChat] %d attachment(s) could not be received",
                failed_files,
            )
        if not text and not files and not failed_files:
            return
        thread_ts = (
            context_token
            or str(
                raw_message.get("client_id")
                or raw_message.get("msg_id")
                or ""
            ).strip()
            or None
        )
        if context_token:
            self._context_tokens_by_chat[chat_id] = context_token
            if thread_ts:
                self._context_tokens_by_thread[thread_ts] = context_token
        published = False
        try:
            inbound = self._make_inbound(
                chat_id=chat_id,
                user_id=chat_id,
                text=text,
                msg_type=(
                    InboundMessageType.COMMAND
                    if is_known_channel_command(text)
                    else InboundMessageType.CHAT
                ),
                thread_ts=thread_ts,
                files=files,
                metadata={
                    "context_token": context_token,
                    "ilink_user_id": chat_id,
                    "message_id": str(
                        raw_message.get("message_id")
                        or raw_message.get("msg_id")
                        or ""
                    ).strip(),
                    "ref_msg": self._extract_ref_message(raw_message),
                    "litflow_wechat_attachment_failures": failed_files,
                },
            )
            inbound.topic_id = None
            inbound = await self._attach_connection_identity(inbound)
            if failed_files:
                inbound.metadata["litflow_wechat_attachment_failures"] = failed_files
            published = await self._publish_inbound_or_drop(inbound)
        finally:
            if not published:
                await cleanup_inbound_files(files)

    async def _attach_connection_identity(self, inbound: InboundMessage) -> InboundMessage:
        peer_user_id = str(inbound.user_id or "").strip()
        if not peer_user_id:
            raise PermissionError("WeChat sender identity is missing")
        if self._peer_user_id and peer_user_id != self._peer_user_id:
            raise PermissionError("This personal ClawBot is already bound to another sender")
        allowed = await self._wechat_api.claim_peer(
            self._binding_id,
            self._owner_user_id,
            peer_user_id,
        )
        if not allowed:
            raise PermissionError("WeChat binding is unavailable or already owned")
        self._peer_user_id = peer_user_id
        inbound.owner_user_id = self._owner_user_id
        inbound.connection_id = self._binding_id
        inbound.metadata["binding_id"] = self._binding_id
        inbound.metadata["preferred_thread_id"] = _thread_id(
            self._binding_id,
            peer_user_id,
        )
        return inbound

    async def _remember_notification_context(self, **kwargs: Any) -> None:
        # 首版只保证在最近一次入站会话上下文中回复，定时主动推送另行设计。
        del kwargs


@dataclass
class _Runtime:
    binding: dict[str, Any]
    signature: tuple[str, str, str, str]
    bus: MessageBus
    manager: ChannelManager
    channel: PersonalWechatChannel


@dataclass
class _QRSession:
    owner_user_id: str
    id: str = field(default_factory=lambda: secrets.token_urlsafe(24))
    status: str = "pending"
    qrcode: str = ""
    qrcode_content: str = ""
    base_url: str = _ILINK_BASE_URL
    error: str | None = None
    verify_code: str | None = None
    expires_at: float = field(
        default_factory=lambda: time.monotonic() + _SESSION_TTL_SECONDS
    )
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def response(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "status": self.status,
            "qrcode_content": self.qrcode_content,
            "expires_in": max(0, int(self.expires_at - time.monotonic())),
            "error": self.error,
        }


class WechatBridge:
    def __init__(self, literature_client: Any, service_url: str) -> None:
        self.api = WechatApiClient(literature_client)
        self.service_url = service_url
        self._runtimes: dict[str, _Runtime] = {}
        self._sessions: dict[str, _QRSession] = {}
        self._reconcile_lock = asyncio.Lock()
        self._task: asyncio.Task | None = None
        self._running = False
        self._http: httpx.AsyncClient | None = None

    async def start(self, deps: Any = None) -> None:
        del deps
        if self._running:
            return
        self._running = True
        self._http = httpx.AsyncClient(timeout=15.0)
        self._task = asyncio.create_task(self._reconcile_loop(), name="litflow-wechat")

    async def stop(self) -> None:
        self._running = False
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        runtimes = list(self._runtimes.values())
        self._runtimes.clear()
        await asyncio.gather(
            *(self._stop_runtime(runtime) for runtime in runtimes),
            return_exceptions=True,
        )
        if self._http is not None:
            await self._http.aclose()
            self._http = None

    async def _reconcile_loop(self) -> None:
        while self._running:
            try:
                await self.reconcile()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning(
                    "[LitFlow WeChat] binding reconciliation failed: %s",
                    type(exc).__name__,
                )
            await asyncio.sleep(_POLL_INTERVAL_SECONDS)

    async def reconcile(self) -> None:
        async with self._reconcile_lock:
            active = await self.api.list_active()
            wanted = {
                str(binding["id"]): binding
                for binding in active
                if binding.get("status") == "connected" and binding.get("bot_token")
            }
            for binding_id, runtime in list(self._runtimes.items()):
                binding = wanted.get(binding_id)
                if binding is None or self._signature(binding) != runtime.signature:
                    try:
                        await self._stop_runtime(runtime, discard_pending=True)
                    except Exception:
                        logger.exception("[LitFlow WeChat] failed to stop binding worker")
                    else:
                        self._runtimes.pop(binding_id, None)
            for binding_id, binding in wanted.items():
                if binding_id not in self._runtimes:
                    try:
                        self._runtimes[binding_id] = await self._start_runtime(binding)
                    except Exception as exc:
                        logger.warning(
                            "[LitFlow WeChat] failed to start binding worker: %s",
                            type(exc).__name__,
                        )
                        try:
                            await self.api.update_status(
                                binding_id,
                                "failed",
                                "微信机器人启动失败，请重新扫码绑定",
                            )
                        except Exception:
                            logger.warning(
                                "[LitFlow WeChat] failed to record worker startup failure"
                            )

    @staticmethod
    def _signature(binding: Mapping[str, Any]) -> tuple[str, str, str, str]:
        token_digest = hashlib.sha256(
            str(binding.get("bot_token") or "").encode("utf-8")
        ).hexdigest()
        return (
            str(binding.get("id") or ""),
            str(binding.get("owner_user_id") or ""),
            str(binding.get("base_url") or ""),
            token_digest,
        )

    async def _start_runtime(self, binding: dict[str, Any]) -> _Runtime:
        binding_id = str(binding["id"])
        state_root = Path(
            os.getenv(
                "LITFLOW_WECHAT_STATE_DIR",
                "/app/backend/.deer-flow/litflow-wechat",
            )
        )
        state_dir = state_root / binding_id
        config = {
            "bot_token": str(binding["bot_token"]),
            "ilink_bot_id": str(binding.get("ilink_bot_id") or ""),
            "base_url": str(binding.get("base_url") or _ILINK_BASE_URL),
            "channel_version": _ILINK_CHANNEL_VERSION,
            "ilink_app_id": "bot",
            "qrcode_login_enabled": False,
            "state_dir": str(state_dir),
        }
        bus = MessageBus()
        channel = PersonalWechatChannel(
            bus,
            config,
            binding=binding,
            api=self.api,
        )
        manager = ChannelManager(
            bus,
            JsonChannelStore(state_dir / "threads.json"),
            max_concurrency=1,
            langgraph_url=os.getenv(
                "DEER_FLOW_CHANNELS_LANGGRAPH_URL",
                "http://127.0.0.1:8001/api",
            ),
            gateway_url=os.getenv(
                "DEER_FLOW_CHANNELS_GATEWAY_URL",
                "http://127.0.0.1:8001",
            ),
            require_bound_identity=False,
        )
        await manager.start()
        try:
            await channel.start()
        except Exception:
            await manager.stop()
            raise
        logger.info("[LitFlow WeChat] started personal ClawBot worker")
        return _Runtime(
            binding=binding,
            signature=self._signature(binding),
            bus=bus,
            manager=manager,
            channel=channel,
        )

    async def _stop_runtime(
        self,
        runtime: _Runtime,
        *,
        discard_pending: bool = False,
    ) -> None:
        try:
            if discard_pending:
                await runtime.channel.discard_pending()
            await runtime.channel.stop()
        finally:
            await runtime.manager.stop()

    async def status(self, owner_user_id: str) -> dict[str, Any]:
        try:
            result = await self.api.status(owner_user_id)
        except Exception as exc:
            return {
                "enabled": True,
                "configured": False,
                "binding": None,
                "service_error": str(exc),
            }
        binding = result.get("binding") if isinstance(result, dict) else None
        binding_id = str(binding.get("id")) if isinstance(binding, dict) else ""
        result["worker_connected"] = bool(
            binding_id
            and binding_id in self._runtimes
            and self._runtimes[binding_id].channel.is_running
        )
        return result

    async def start_qr(self, owner_user_id: str) -> dict[str, Any]:
        if self._http is None:
            raise WechatBridgeError("微信桥接服务尚未启动", 503)
        now = time.monotonic()
        for session in list(self._sessions.values()):
            if session.expires_at + 600 <= now:
                self._sessions.pop(session.id, None)
            elif session.expires_at <= now:
                session.status = "expired"
            elif (
                session.owner_user_id == owner_user_id
                and session.status in _ACTIVE_QR_STATUSES
            ):
                session.status = "expired"
        session = _QRSession(owner_user_id=owner_user_id)
        try:
            response = await self._http.post(
                f"{_ILINK_BASE_URL}/ilink/bot/get_bot_qrcode",
                params={"bot_type": 3},
                json={"local_token_list": []},
                headers=self._qr_headers(),
            )
            response.raise_for_status()
            data = response.json()
        except (httpx.HTTPError, ValueError):
            raise WechatBridgeError("无法获取微信绑定二维码，请稍后重试", 502) from None
        qrcode = data.get("qrcode") if isinstance(data, dict) else None
        content = data.get("qrcode_img_content") if isinstance(data, dict) else None
        if (
            not isinstance(qrcode, str)
            or not qrcode.strip()
            or not isinstance(content, str)
            or not content.strip()
            or len(content.encode("utf-8")) > 2048
        ):
            raise WechatBridgeError("微信返回了无效的绑定二维码", 502)
        session.qrcode = qrcode.strip()
        session.qrcode_content = content.strip()
        self._sessions[session.id] = session
        return session.response()

    async def poll_qr(
        self,
        owner_user_id: str,
        session_id: str,
        verify_code: str | None = None,
    ) -> dict[str, Any]:
        if self._http is None:
            raise WechatBridgeError("微信桥接服务尚未启动", 503)
        session = self._sessions.get(session_id)
        if session is None or session.owner_user_id != owner_user_id:
            raise WechatBridgeError("微信绑定会话不存在，请重新开始", 404)
        async with session.lock:
            if session.status not in _ACTIVE_QR_STATUSES:
                return session.response()
            if time.monotonic() >= session.expires_at:
                session.status = "expired"
                return session.response()
            if verify_code is not None:
                if session.status != "verification_required" or not re.fullmatch(
                    r"[0-9]{1,16}",
                    verify_code,
                ):
                    raise WechatBridgeError("请输入微信中显示的数字验证码", 400)
                session.verify_code = verify_code
            submitted_code = session.verify_code
            params = {"qrcode": session.qrcode}
            if submitted_code:
                params["verify_code"] = submitted_code
            try:
                response = await self._http.get(
                    f"{session.base_url}/ilink/bot/get_qrcode_status",
                    params=params,
                    headers=self._app_headers(),
                    timeout=35.0,
                )
                response.raise_for_status()
                data = response.json()
            except httpx.TimeoutException:
                if submitted_code:
                    session.error = "network"
                return session.response()
            except (httpx.HTTPError, ValueError):
                session.error = "network"
                return session.response()
            if not isinstance(data, dict):
                session.status = "failed"
                session.error = "invalid_response"
                return session.response()
            status = str(data.get("status") or "").strip().lower()
            if status not in {"wait", "pending", "scaned_but_redirect"}:
                session.verify_code = None
            if status == "confirmed":
                await self._confirm_qr(owner_user_id, session, data)
            elif status == "scaned_but_redirect":
                try:
                    session.base_url = _wechat_origin(
                        f"https://{data.get('redirect_host', '')}"
                    )
                    session.status = "scanned"
                    session.error = None
                except ValueError:
                    session.status = "failed"
                    session.error = "invalid_response"
            elif status == "need_verifycode":
                session.status = "verification_required"
                session.error = "verification_rejected" if submitted_code else None
            elif status in {"binded_redirect", "verify_code_blocked"}:
                session.status = "failed"
                session.error = (
                    "already_bound"
                    if status == "binded_redirect"
                    else "verification_blocked"
                )
            elif status in {"expired", "canceled", "cancelled", "invalid", "failed"}:
                session.status = "expired" if status == "expired" else "failed"
                session.error = None
            elif status in {"scanned", "scaned"}:
                session.status = "scanned"
                session.error = None
            elif status in {"wait", "pending"}:
                session.status = "scanned" if submitted_code else "pending"
                session.error = None
            else:
                session.status = "failed"
                session.error = "invalid_response"
            return session.response()

    async def _confirm_qr(
        self,
        owner_user_id: str,
        session: _QRSession,
        data: Mapping[str, Any],
    ) -> None:
        token = data.get("bot_token")
        if not isinstance(token, str) or not token.strip():
            session.status = "failed"
            session.error = "invalid_response"
            return
        try:
            base_url = (
                _wechat_origin(data.get("baseurl"))
                if data.get("baseurl")
                else session.base_url
            )
        except ValueError:
            session.status = "failed"
            session.error = "invalid_response"
            return
        session.status = "failed"
        try:
            await self.api.store_binding(
                owner_user_id,
                bot_token=token.strip(),
                ilink_bot_id=str(data.get("ilink_bot_id") or "").strip(),
                base_url=base_url,
            )
        except Exception:
            session.error = "invalid_response"
            return
        session.status = "confirmed"
        session.error = None
        try:
            await self.reconcile()
        except Exception as exc:
            logger.warning(
                "[LitFlow WeChat] binding saved but worker start will retry: %s",
                type(exc).__name__,
            )

    async def cancel_qr(self, owner_user_id: str, session_id: str) -> None:
        session = self._sessions.get(session_id)
        if session is None or session.owner_user_id != owner_user_id:
            raise WechatBridgeError("微信绑定会话不存在", 404)
        session.status = "expired"

    async def disconnect(self, owner_user_id: str) -> bool:
        disconnected = await self.api.disconnect(owner_user_id)
        for binding_id, runtime in list(self._runtimes.items()):
            if runtime.binding.get("owner_user_id") == owner_user_id:
                await self._stop_runtime(runtime, discard_pending=True)
                self._runtimes.pop(binding_id, None)
        return disconnected

    @staticmethod
    def _app_headers() -> dict[str, str]:
        return {
            "iLink-App-Id": "bot",
            "iLink-App-ClientVersion": _ILINK_CLIENT_VERSION,
        }

    @classmethod
    def _qr_headers(cls) -> dict[str, str]:
        return {
            "Content-Type": "application/json",
            "AuthorizationType": "ilink_bot_token",
            "X-WECHAT-UIN": base64.b64encode(
                str(secrets.randbits(32)).encode("utf-8")
            ).decode("ascii"),
            **cls._app_headers(),
        }


class WechatPollRequest(BaseModel):
    verify_code: str | None = Field(
        default=None,
        pattern=r"^[0-9]{1,16}$",
    )


def create_wechat_router(bridge: WechatBridge) -> APIRouter:
    router = APIRouter(prefix="/api/litflow/wechat", tags=["litflow-wechat"])

    async def owner_user_id(request: Request) -> str:
        user = await get_current_user_from_request(request)
        user_id = getattr(user, "id", None)
        if not user_id:
            raise HTTPException(status_code=401, detail="需要有效的登录身份")
        return str(user_id)

    async def call(awaitable: Any) -> dict[str, Any]:
        try:
            return await awaitable
        except WechatBridgeError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from None

    @router.get("/status")
    async def get_status(request: Request) -> dict[str, Any]:
        return await call(bridge.status(await owner_user_id(request)))

    @router.post("/qr")
    async def start_qr(request: Request) -> dict[str, Any]:
        return await call(bridge.start_qr(await owner_user_id(request)))

    @router.post("/qr/{session_id}/poll")
    async def poll_qr(
        session_id: str,
        request: Request,
        body: WechatPollRequest | None = None,
    ) -> dict[str, Any]:
        return await call(
            bridge.poll_qr(
                await owner_user_id(request),
                session_id,
                body.verify_code if body else None,
            )
        )

    @router.delete("/qr/{session_id}", status_code=204)
    async def cancel_qr(session_id: str, request: Request) -> None:
        await call(bridge.cancel_qr(await owner_user_id(request), session_id))

    @router.delete("/connection")
    async def disconnect(request: Request) -> dict[str, bool]:
        return await call(bridge.disconnect(await owner_user_id(request)))

    return router
