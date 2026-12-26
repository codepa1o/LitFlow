from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest


MODULE_PATH = (
    Path(__file__).resolve().parents[1]
    / "deerflow_extension_literature"
    / "knowledge_runtime.py"
)
SPEC = importlib.util.spec_from_file_location("knowledge_runtime", MODULE_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("无法加载 knowledge_runtime")
knowledge_runtime = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(knowledge_runtime)

LITFLOW_RAG_METADATA_KEY = knowledge_runtime.LITFLOW_RAG_METADATA_KEY
bind_litflow_rag_metadata = knowledge_runtime.bind_litflow_rag_metadata
enrich_litflow_ai_event = knowledge_runtime.enrich_litflow_ai_event
reset_litflow_rag_metadata = knowledge_runtime.reset_litflow_rag_metadata


class LitFlowKnowledgeRuntimeTests(unittest.TestCase):
    def test_keeps_valid_refs_and_removes_invalid_refs(self) -> None:
        token = bind_litflow_rag_metadata(
            {
                "schemaVersion": 1,
                "enabled": True,
                "evidence": [{"refId": "E1", "quote": "evidence"}],
                "degraded": False,
                "degradedReasons": [],
            }
        )
        try:
            event = enrich_litflow_ai_event(
                {
                    "content": "有效结论 [E1]，错误结论 [E9]。",
                    "additional_kwargs": {},
                }
            )
        finally:
            reset_litflow_rag_metadata(token)

        self.assertEqual(event["content"], "有效结论 [E1]，错误结论。")
        metadata = event["additional_kwargs"][LITFLOW_RAG_METADATA_KEY]
        self.assertEqual(metadata["citedRefIds"], ["E1"])
        self.assertEqual(metadata["invalidCitations"], ["E9"])
        self.assertEqual(metadata["citationStatus"], "invalid_removed")
        self.assertTrue(metadata["degraded"])

    def test_removes_all_citations_when_evidence_is_empty(self) -> None:
        token = bind_litflow_rag_metadata(
            {
                "schemaVersion": 1,
                "enabled": True,
                "evidence": [],
                "degraded": True,
                "degradedReasons": ["no_matching_evidence"],
            }
        )
        try:
            event = enrich_litflow_ai_event(
                {
                    "content": "没有证据却引用 [E1]。",
                    "additional_kwargs": {},
                }
            )
        finally:
            reset_litflow_rag_metadata(token)

        self.assertEqual(event["content"], "没有证据却引用。")
        metadata = event["additional_kwargs"][LITFLOW_RAG_METADATA_KEY]
        self.assertEqual(metadata["citedRefIds"], [])
        self.assertEqual(metadata["invalidCitations"], ["E1"])
        self.assertEqual(metadata["citationStatus"], "no_evidence")


if __name__ == "__main__":
    unittest.main()
