from __future__ import annotations

import asyncio
import importlib.util
import shutil
import tempfile
import unittest
from functools import partial
from pathlib import Path


@unittest.skipUnless(
    importlib.util.find_spec("app.channels.message_bus"),
    "Gateway channel runtime is only installed in the LitFlow gateway image",
)
class WechatInboundBatchTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        from app.channels.message_bus import INBOUND_FILE_CLEANUP_KEY, InboundMessage
        from deerflow_extension_literature.wechat_batch import WechatInboundBatcher

        self.temp_dir = tempfile.TemporaryDirectory()
        self.state_dir = Path(self.temp_dir.name)
        self.addCleanup(self.temp_dir.cleanup)
        self.cleanup_key = INBOUND_FILE_CLEANUP_KEY
        self.message_type = InboundMessage
        self.batcher_type = WechatInboundBatcher
        self.published = []

    async def _publish(self, message) -> bool:
        self.published.append(message)
        return True

    def _message(
        self,
        *,
        message_id: str,
        text: str = "",
        files: list[dict] | None = None,
        context_token: str = "",
        failures: int = 0,
    ):
        return self.message_type(
            channel_name="wechat",
            chat_id="peer-1",
            user_id="peer-1",
            text=text,
            thread_ts=context_token or None,
            connection_id="binding-1",
            owner_user_id="owner-1",
            files=files or [],
            metadata={
                "message_id": message_id,
                "context_token": context_token,
                "binding_id": "binding-1",
                "preferred_thread_id": "thread-fixed",
                "litflow_wechat_attachment_failures": failures,
            },
        )

    def _file(self, name: str, content: bytes) -> dict:
        directory = self.state_dir / "downloads" / f"inbound-{name}"
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / name
        path.write_bytes(content)
        return {
            "type": "file",
            "filename": name,
            "path": str(path),
            "size": len(content),
            "mime_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "source": "wechat",
            self.cleanup_key: partial(shutil.rmtree, directory),
        }

    async def test_file_and_following_text_become_one_turn(self) -> None:
        batcher = self.batcher_type(
            self.state_dir,
            self._publish,
            idle_seconds=0.1,
            max_seconds=1.0,
        )
        await batcher.start()
        try:
            await batcher.add(
                self._message(
                    message_id="file-1",
                    files=[self._file("thesis.docx", b"document")],
                    context_token="ctx-1",
                )
            )
            await batcher.add(
                self._message(
                    message_id="text-1",
                    text="这个文档中是什么内容？",
                    context_token="ctx-2",
                )
            )
            await asyncio.sleep(0.25)
        finally:
            await batcher.stop()

        self.assertEqual(len(self.published), 1)
        merged = self.published[0]
        self.assertEqual(merged.text, "这个文档中是什么内容？")
        self.assertEqual([item["filename"] for item in merged.files], ["thesis.docx"])
        self.assertEqual(merged.metadata["context_token"], "ctx-2")
        self.assertEqual(merged.metadata["preferred_thread_id"], "thread-fixed")
        batch = merged.metadata["litflow_wechat_batch"]
        self.assertEqual(batch["source_message_ids"], ["file-1", "text-1"])
        self.assertEqual(
            [item["type"] for item in batch["ordered_items"]],
            ["file", "text"],
        )
        await self._cleanup_message(merged)

    async def test_gap_between_messages_creates_two_turns(self) -> None:
        batcher = self.batcher_type(
            self.state_dir,
            self._publish,
            idle_seconds=0.1,
            max_seconds=1.0,
        )
        await batcher.start()
        try:
            await batcher.add(self._message(message_id="m-1", text="第一问"))
            await asyncio.sleep(0.2)
            await batcher.add(self._message(message_id="m-2", text="第二问"))
            await asyncio.sleep(0.2)
        finally:
            await batcher.stop()

        self.assertEqual([message.text for message in self.published], ["第一问", "第二问"])

    async def test_pending_batch_survives_worker_restart(self) -> None:
        first = self.batcher_type(
            self.state_dir,
            self._publish,
            idle_seconds=1.0,
            max_seconds=2.0,
        )
        await first.start()
        await first.add(
            self._message(
                message_id="file-restart",
                files=[self._file("restart.docx", b"restart")],
            )
        )
        await first.stop()
        self.assertEqual(self.published, [])

        restored = self.batcher_type(
            self.state_dir,
            self._publish,
            idle_seconds=0.1,
            max_seconds=1.0,
        )
        await restored.start()
        try:
            await asyncio.sleep(0.25)
        finally:
            await restored.stop()

        self.assertEqual(len(self.published), 1)
        self.assertEqual(self.published[0].files[0]["filename"], "restart.docx")
        self.assertEqual(self.published[0].text, "请阅读并分析这些文件。")
        await self._cleanup_message(self.published[0])

    async def test_failed_attachment_adds_one_consolidated_notice(self) -> None:
        batcher = self.batcher_type(
            self.state_dir,
            self._publish,
            idle_seconds=0.1,
            max_seconds=1.0,
        )
        await batcher.start()
        try:
            await batcher.add(
                self._message(
                    message_id="failed-file",
                    failures=2,
                    context_token="ctx-failed",
                )
            )
            await asyncio.sleep(0.2)
        finally:
            await batcher.stop()

        self.assertEqual(len(self.published), 1)
        merged = self.published[0]
        self.assertIn("有 2 个附件未能接收或已失效", merged.text)
        self.assertEqual(
            merged.metadata["litflow_wechat_batch"]["attachment_failures"],
            2,
        )

    async def test_channel_groups_file_like_message_with_following_text(self) -> None:
        from app.channels.message_bus import MessageBus
        from deerflow_extension_literature.wechat_bridge import PersonalWechatChannel

        class FakeApi:
            async def claim_peer(self, binding_id, owner_user_id, peer_user_id):
                del binding_id, owner_user_id, peer_user_id
                return True

            async def update_status(self, binding_id, status, last_error=""):
                del binding_id, status, last_error

        bus = MessageBus()
        channel = PersonalWechatChannel(
            bus,
            {
                "bot_token": "test-token",
                "state_dir": str(self.state_dir),
                "channel_version": "3.0.0/litflow-test",
                "ilink_app_id": "bot",
            },
            binding={
                "id": "binding-channel",
                "owner_user_id": "owner-channel",
                "peer_user_id": "peer-channel",
            },
            api=FakeApi(),
        )
        try:
            await channel._handle_update(
                {
                    "message_id": "raw-file",
                    "message_type": 1,
                    "from_user_id": "peer-channel",
                    "context_token": "ctx-file",
                    "item_list": [{"type": 4}],
                }
            )
            await channel._handle_update(
                {
                    "message_id": "raw-text",
                    "message_type": 1,
                    "from_user_id": "peer-channel",
                    "context_token": "ctx-text",
                    "item_list": [
                        {"type": 1, "text_item": {"text": "这个文档中是什么内容？"}}
                    ],
                }
            )
            merged = await asyncio.wait_for(bus.get_inbound(), timeout=1.0)
            with self.assertRaises(asyncio.TimeoutError):
                await asyncio.wait_for(bus.get_inbound(), timeout=0.15)
        finally:
            await channel.stop()

        self.assertIn("这个文档中是什么内容？", merged.text)
        self.assertIn("有 1 个附件未能接收或已失效", merged.text)
        self.assertEqual(
            merged.metadata["litflow_wechat_batch"]["source_message_ids"],
            ["raw-file", "raw-text"],
        )
        self.assertEqual(merged.metadata["context_token"], "ctx-text")

    async def _cleanup_message(self, message) -> None:
        from app.channels.message_bus import cleanup_inbound_files

        await cleanup_inbound_files(message.files)


if __name__ == "__main__":
    unittest.main()
