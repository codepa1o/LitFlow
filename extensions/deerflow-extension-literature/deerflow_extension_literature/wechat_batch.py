from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import shutil
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Any, Mapping

from app.channels.message_bus import (
    INBOUND_FILE_CLEANUP_KEY,
    InboundMessage,
    cleanup_inbound_files,
)

logger = logging.getLogger(__name__)

_STATE_VERSION = 1
_FILE_FIELDS = (
    "type",
    "filename",
    "path",
    "size",
    "mime_type",
    "source",
    "message_item_type",
)


@dataclass
class PendingItem:
    item_id: str
    text: str
    files: list[dict[str, Any]]
    context_token: str
    thread_ts: str | None
    ref_msg: dict[str, Any] | None
    routing_metadata: dict[str, Any]
    created_at: float
    attachment_failures: int = 0


@dataclass
class PendingBatch:
    chat_id: str
    user_id: str
    owner_user_id: str | None
    connection_id: str | None
    workspace_id: str | None
    first_at: float
    last_at: float
    items: list[PendingItem] = field(default_factory=list)


class WechatInboundBatcher:
    """把同一私聊中连续到达的文件和文字合并成一个 Agent Turn。"""

    def __init__(
        self,
        state_dir: Path,
        publish: Callable[[InboundMessage], Awaitable[bool]],
        *,
        idle_seconds: float,
        max_seconds: float,
    ) -> None:
        self._state_dir = state_dir.resolve()
        self._state_path = self._state_dir / "pending-batches.json"
        self._publish = publish
        self._idle_seconds = max(0.05, min(idle_seconds, 30.0))
        self._max_seconds = max(self._idle_seconds, min(max_seconds, 120.0))
        self._batches: dict[str, PendingBatch] = {}
        self._timers: dict[str, asyncio.Task[None]] = {}
        self._lock = asyncio.Lock()

    async def start(self) -> None:
        payload = await asyncio.to_thread(self._read_state)
        async with self._lock:
            for raw_batch in payload.get("batches", []):
                batch = self._restore_batch(raw_batch)
                if batch is not None and batch.items:
                    self._batches[batch.chat_id] = batch
            for batch in self._batches.values():
                self._schedule_locked(batch)

    async def stop(self) -> None:
        async with self._lock:
            tasks = list(self._timers.values())
            self._timers.clear()
            for task in tasks:
                task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def discard(self) -> None:
        await self.stop()
        files: list[dict[str, Any]] = []
        async with self._lock:
            for batch in self._batches.values():
                for item in batch.items:
                    files.extend(item.files)
            self._batches.clear()
            await self._persist_locked()
        if files:
            await cleanup_inbound_files(files)

    async def flush_now(self, chat_id: str) -> bool:
        return await self._flush(chat_id)

    async def add(self, message: InboundMessage) -> bool:
        now = time.time()
        item_id = str(message.metadata.get("message_id") or "").strip()
        if not item_id:
            item_id = f"anonymous-{uuid.uuid4().hex}"
        duplicate_files: list[dict[str, Any]] = []
        async with self._lock:
            batch = self._batches.get(message.chat_id)
            if batch is None:
                batch = PendingBatch(
                    chat_id=message.chat_id,
                    user_id=message.user_id,
                    owner_user_id=message.owner_user_id,
                    connection_id=message.connection_id,
                    workspace_id=message.workspace_id,
                    first_at=now,
                    last_at=now,
                )
                self._batches[message.chat_id] = batch
            duplicate = any(item.item_id == item_id for item in batch.items)
            if duplicate:
                duplicate_files.extend(message.files)
            else:
                batch.items.append(self._pending_item(message, item_id))
                batch.last_at = now
            await self._persist_locked()
            self._schedule_locked(batch)
        if duplicate_files:
            return await self._cleanup_duplicate_files(duplicate_files)
        return True

    @staticmethod
    async def _cleanup_duplicate_files(files: list[dict[str, Any]]) -> bool:
        await cleanup_inbound_files(files)
        return True

    @staticmethod
    def _pending_item(message: InboundMessage, item_id: str) -> PendingItem:
        metadata = message.metadata if isinstance(message.metadata, dict) else {}
        routing_metadata = {
            key: metadata[key]
            for key in ("binding_id", "preferred_thread_id")
            if key in metadata
        }
        ref_msg = metadata.get("ref_msg")
        return PendingItem(
            item_id=item_id,
            text=message.text.strip(),
            files=list(message.files),
            context_token=str(metadata.get("context_token") or "").strip(),
            thread_ts=message.thread_ts,
            ref_msg=dict(ref_msg) if isinstance(ref_msg, Mapping) else None,
            routing_metadata=routing_metadata,
            created_at=message.created_at,
            attachment_failures=max(
                0,
                int(metadata.get("litflow_wechat_attachment_failures") or 0),
            ),
        )

    def _schedule_locked(self, batch: PendingBatch) -> None:
        due_at = min(
            batch.last_at + self._idle_seconds,
            batch.first_at + self._max_seconds,
        )
        delay = max(0.0, due_at - time.time())
        self._schedule_after_locked(batch.chat_id, delay)

    def _schedule_after_locked(self, chat_id: str, delay: float) -> None:
        current = self._timers.get(chat_id)
        if current is not None and not current.done():
            current.cancel()
        task = asyncio.create_task(
            self._flush_after(chat_id, delay),
            name=f"litflow-wechat-batch-{chat_id}",
        )
        self._timers[chat_id] = task
        task.add_done_callback(
            lambda finished, key=chat_id: self._timer_finished(key, finished)
        )

    def _timer_finished(self, chat_id: str, task: asyncio.Task[None]) -> None:
        if self._timers.get(chat_id) is task:
            self._timers.pop(chat_id, None)
        if task.cancelled():
            return
        exc = task.exception()
        if exc is not None:
            logger.error(
                "[LitFlow WeChat] batch timer failed: %s",
                type(exc).__name__,
                exc_info=(type(exc), exc, exc.__traceback__),
            )

    async def _flush_after(self, chat_id: str, delay: float) -> None:
        if delay > 0:
            await asyncio.sleep(delay)
        await self._flush(chat_id)

    async def _flush(self, chat_id: str) -> bool:
        async with self._lock:
            batch = self._batches.get(chat_id)
            if batch is None or not batch.items:
                self._batches.pop(chat_id, None)
                await self._persist_locked()
                return True
            current = self._timers.get(chat_id)
            if current is not None and current is not asyncio.current_task():
                current.cancel()
            self._timers.pop(chat_id, None)
            merged = self._merge(batch)
            try:
                published = await self._publish(merged)
            except Exception as exc:
                logger.warning(
                    "[LitFlow WeChat] failed to publish merged turn: %s",
                    type(exc).__name__,
                )
                published = False
            if not published:
                self._schedule_after_locked(chat_id, 1.0)
                return False
            self._batches.pop(chat_id, None)
            await self._persist_locked()
            return True

    def _merge(self, batch: PendingBatch) -> InboundMessage:
        text_parts: list[str] = []
        files: list[dict[str, Any]] = []
        ordered_items: list[dict[str, Any]] = []
        source_ids: list[str] = []
        attachment_failures = 0
        context_token = ""
        thread_ts: str | None = None
        ref_msg: dict[str, Any] | None = None
        routing_metadata: dict[str, Any] = {}
        has_user_text = False
        for item in batch.items:
            source_ids.append(item.item_id)
            if item.text:
                has_user_text = True
                text_parts.append(item.text)
                ordered_items.append({"type": "text", "text": item.text})
            for file in item.files:
                files.append(file)
                ordered_items.append(
                    {
                        "type": "file",
                        "filename": str(file.get("filename") or ""),
                    }
                )
            if item.attachment_failures:
                attachment_failures += item.attachment_failures
                ordered_items.append(
                    {
                        "type": "attachment_error",
                        "count": item.attachment_failures,
                    }
                )
            if item.context_token:
                context_token = item.context_token
            if item.thread_ts:
                thread_ts = item.thread_ts
            if item.ref_msg is not None:
                ref_msg = item.ref_msg
            routing_metadata.update(item.routing_metadata)
        if not has_user_text and files:
            text_parts.append("请阅读并分析这些文件。")
        if attachment_failures:
            text_parts.append(
                f"[微信附件接收提示：有 {attachment_failures} 个附件未能接收或已失效，请重新发送。]"
            )
        digest = hashlib.sha256(
            json.dumps(source_ids, ensure_ascii=False, separators=(",", ":")).encode(
                "utf-8"
            )
        ).hexdigest()[:32]
        batch_id = f"wechat-batch:{digest}"
        metadata: dict[str, Any] = {
            **routing_metadata,
            "context_token": context_token,
            "ilink_user_id": batch.user_id,
            "message_id": batch_id,
            "litflow_wechat_batch": {
                "version": 1,
                "source_message_ids": source_ids,
                "ordered_items": ordered_items,
                "attachment_failures": attachment_failures,
            },
        }
        if ref_msg is not None:
            metadata["ref_msg"] = ref_msg
        return InboundMessage(
            channel_name="wechat",
            chat_id=batch.chat_id,
            user_id=batch.user_id,
            text="\n\n".join(text_parts),
            thread_ts=thread_ts or context_token or None,
            connection_id=batch.connection_id,
            owner_user_id=batch.owner_user_id,
            workspace_id=batch.workspace_id,
            files=files,
            metadata=metadata,
            created_at=batch.first_at,
        )

    async def _persist_locked(self) -> None:
        payload = {
            "version": _STATE_VERSION,
            "batches": [self._serialize_batch(batch) for batch in self._batches.values()],
        }
        try:
            await asyncio.to_thread(self._write_state, payload)
        except OSError:
            logger.warning("[LitFlow WeChat] failed to persist pending message batches")

    def _write_state(self, payload: dict[str, Any]) -> None:
        self._state_dir.mkdir(parents=True, exist_ok=True)
        temp = self._state_path.with_suffix(".tmp")
        temp.write_text(
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )
        os.chmod(temp, 0o600)
        temp.replace(self._state_path)

    def _read_state(self) -> dict[str, Any]:
        if not self._state_path.exists():
            return {"version": _STATE_VERSION, "batches": []}
        try:
            payload = json.loads(self._state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            logger.warning("[LitFlow WeChat] failed to read pending message batches")
            return {"version": _STATE_VERSION, "batches": []}
        if not isinstance(payload, dict) or payload.get("version") != _STATE_VERSION:
            logger.warning("[LitFlow WeChat] ignored unsupported pending batch state")
            return {"version": _STATE_VERSION, "batches": []}
        return payload

    @staticmethod
    def _serialize_file(file: Mapping[str, Any]) -> dict[str, Any]:
        return {
            key: file[key]
            for key in _FILE_FIELDS
            if key in file and isinstance(file[key], (str, int, float, bool, type(None)))
        }

    @staticmethod
    def _serialize_batch(batch: PendingBatch) -> dict[str, Any]:
        return {
            "chat_id": batch.chat_id,
            "user_id": batch.user_id,
            "owner_user_id": batch.owner_user_id,
            "connection_id": batch.connection_id,
            "workspace_id": batch.workspace_id,
            "first_at": batch.first_at,
            "last_at": batch.last_at,
            "items": [
                {
                    "item_id": item.item_id,
                    "text": item.text,
                    "files": [
                        WechatInboundBatcher._serialize_file(file)
                        for file in item.files
                    ],
                    "context_token": item.context_token,
                    "thread_ts": item.thread_ts,
                    "ref_msg": item.ref_msg,
                    "routing_metadata": item.routing_metadata,
                    "created_at": item.created_at,
                    "attachment_failures": item.attachment_failures,
                }
                for item in batch.items
            ],
        }

    def _restore_batch(self, raw: Any) -> PendingBatch | None:
        if not isinstance(raw, dict):
            return None
        chat_id = raw.get("chat_id")
        user_id = raw.get("user_id")
        if not isinstance(chat_id, str) or not isinstance(user_id, str):
            return None
        items: list[PendingItem] = []
        raw_items = raw.get("items")
        if not isinstance(raw_items, list):
            return None
        for raw_item in raw_items:
            if not isinstance(raw_item, dict):
                continue
            item_id = raw_item.get("item_id")
            if not isinstance(item_id, str) or not item_id:
                continue
            files: list[dict[str, Any]] = []
            missing = 0
            raw_files = raw_item.get("files")
            if isinstance(raw_files, list):
                for raw_file in raw_files:
                    file = self._restore_file(raw_file)
                    if file is None:
                        missing += 1
                    else:
                        files.append(file)
            failures = raw_item.get("attachment_failures", 0)
            failure_count = (
                failures if isinstance(failures, int) and failures >= 0 else 0
            ) + missing
            routing = raw_item.get("routing_metadata")
            ref_msg = raw_item.get("ref_msg")
            items.append(
                PendingItem(
                    item_id=item_id,
                    text=str(raw_item.get("text") or ""),
                    files=files,
                    context_token=str(raw_item.get("context_token") or ""),
                    thread_ts=(
                        str(raw_item["thread_ts"])
                        if isinstance(raw_item.get("thread_ts"), str)
                        else None
                    ),
                    ref_msg=dict(ref_msg) if isinstance(ref_msg, Mapping) else None,
                    routing_metadata=dict(routing) if isinstance(routing, Mapping) else {},
                    created_at=float(raw_item.get("created_at") or time.time()),
                    attachment_failures=failure_count,
                )
            )
        return PendingBatch(
            chat_id=chat_id,
            user_id=user_id,
            owner_user_id=(
                str(raw["owner_user_id"])
                if isinstance(raw.get("owner_user_id"), str)
                else None
            ),
            connection_id=(
                str(raw["connection_id"])
                if isinstance(raw.get("connection_id"), str)
                else None
            ),
            workspace_id=(
                str(raw["workspace_id"])
                if isinstance(raw.get("workspace_id"), str)
                else None
            ),
            first_at=float(raw.get("first_at") or time.time()),
            last_at=float(raw.get("last_at") or time.time()),
            items=items,
        )

    def _restore_file(self, raw: Any) -> dict[str, Any] | None:
        if not isinstance(raw, dict):
            return None
        path_value = raw.get("path")
        if not isinstance(path_value, str) or not path_value:
            return None
        path = Path(path_value)
        try:
            resolved = path.resolve()
            resolved.relative_to(self._state_dir)
        except (OSError, ValueError):
            return None
        if not resolved.is_file() or not resolved.parent.name.startswith("inbound-"):
            return None
        file = {
            key: value
            for key, value in raw.items()
            if key in _FILE_FIELDS
            and isinstance(value, (str, int, float, bool, type(None)))
        }
        file["path"] = str(resolved)
        file[INBOUND_FILE_CLEANUP_KEY] = partial(shutil.rmtree, resolved.parent)
        return file
