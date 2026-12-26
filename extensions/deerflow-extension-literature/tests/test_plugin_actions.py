from __future__ import annotations

import asyncio
import importlib.util
import unittest
from types import SimpleNamespace


@unittest.skipUnless(
    importlib.util.find_spec("deerflow_extension_api"),
    "deerflow_extension_api is only installed in the LitFlow gateway image",
)
class LiteraturePluginActionTests(unittest.TestCase):
    def test_matrix_create_accepts_papers_alias_and_canonicalizes_paper_ids(self) -> None:
        from deerflow_extension_literature import LiteratureClient

        class RecordingClient(LiteratureClient):
            def __init__(self) -> None:
                super().__init__("http://litflow-api:8090")
                self.calls: list[tuple[str, str, dict | None]] = []

            async def request(self, method, path, payload=None, **kwargs):
                self.calls.append((method, path, dict(payload or {})))
                return {"id": "mat-test"}

        client = RecordingClient()
        context = SimpleNamespace(
            principal=SimpleNamespace(user_id="user-test", is_admin=False)
        )
        result = asyncio.run(
            client.action(
                "matrix_create",
                {
                    "papers": ["p-1", "p-2"],
                    "title": "GraphRAG 方法对比",
                    "research_question": "比较这些论文",
                    "custom_fields": [],
                    "template": "cs-ai",
                    "scope": "public",
                },
                context,
            )
        )

        self.assertEqual(result["id"], "mat-test")
        self.assertEqual(len(client.calls), 1)
        method, path, payload = client.calls[0]
        self.assertEqual(method, "POST")
        self.assertEqual(path, "/api/v1/research/matrices")
        self.assertEqual(payload["papers"], ["p-1", "p-2"])
        self.assertEqual(payload["scope"], "public")


if __name__ == "__main__":
    unittest.main()
