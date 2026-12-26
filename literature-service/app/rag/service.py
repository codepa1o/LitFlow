from __future__ import annotations

import time
from collections.abc import Iterable
from typing import Any

from ..survey import LlmConfig
from .answer import generate_rag_answer
from .config import RagConfig, load_rag_config
from .downloader import PdfDownloader
from .indexer import RagIndexer
from .repository import RagRepository
from .retriever import RagRetriever


def merge_allowed_paper_ids(*groups: Iterable[str]) -> list[str]:
    """合并多个可访问范围的论文 ID，并保持首次出现的顺序。"""
    merged: list[str] = []
    seen: set[str] = set()
    for group in groups:
        for raw_id in group:
            paper_id = str(raw_id).strip()
            if paper_id and paper_id not in seen:
                seen.add(paper_id)
                merged.append(paper_id)
    return merged


class RagService:
    def __init__(
        self,
        config: RagConfig,
        repository: RagRepository,
        *,
        retriever: RagRetriever | None = None,
    ) -> None:
        self.config = config
        self.repository = repository
        self.retriever = retriever or RagRetriever(config, repository)

    @property
    def enabled(self) -> bool:
        return bool(self.config.enabled)

    @property
    def available(self) -> bool:
        return bool(self.config.enabled and self.repository.available)

    def retrieve(
        self,
        query: str,
        paper_ids: list[str],
        *,
        limit: int | None = None,
        rerank: bool | None = None,
        scope: str = "personal",
        viewer_user_id: str | None = None,
        year_from: int | None = None,
        year_to: int | None = None,
    ) -> dict[str, Any]:
        if not self.config.enabled:
            return {
                "query": query,
                "evidence": [],
                "engine": "disabled",
                "embeddingModel": "",
                "rerankModel": "",
                "degraded": True,
                "degradedReasons": ["rag_disabled"],
                "latencyMs": 0,
            }
        if not self.repository.available:
            return {
                "query": query,
                "evidence": [],
                "engine": "unavailable",
                "embeddingModel": "",
                "rerankModel": "",
                "degraded": True,
                "degradedReasons": [
                    self.repository.last_error or "rag_storage_unavailable"
                ],
                "latencyMs": 0,
            }
        return self.retriever.retrieve(
            query,
            paper_ids,
            limit=limit,
            rerank=rerank,
            scope=scope,
            viewer_user_id=viewer_user_id,
            year_from=year_from,
            year_to=year_to,
        )

    async def answer(
        self,
        query: str,
        paper_ids: list[str],
        llm: LlmConfig,
        *,
        limit: int | None = None,
        rerank: bool | None = None,
        scope: str = "personal",
        viewer_user_id: str | None = None,
        year_from: int | None = None,
        year_to: int | None = None,
    ) -> dict[str, Any]:
        retrieval = self.retrieve(
            query,
            paper_ids,
            limit=limit,
            rerank=rerank,
            scope=scope,
            viewer_user_id=viewer_user_id,
            year_from=year_from,
            year_to=year_to,
        )
        answer_payload = await generate_rag_answer(
            query,
            list(retrieval.get("evidence") or []),
            llm,
        )
        reasons = list(retrieval.get("degradedReasons") or [])
        answer_reason = str(answer_payload.get("degradedReason") or "")
        if answer_reason and answer_reason not in reasons:
            reasons.append(answer_reason)
        return {
            **retrieval,
            "answer": answer_payload.get("answer") or "",
            "citedRefIds": answer_payload.get("citedRefIds") or [],
            "invalidCitations": answer_payload.get("invalidCitations") or [],
            "model": answer_payload.get("model") or llm.model,
            "degraded": bool(retrieval.get("degraded") or answer_payload.get("degraded")),
            "degradedReasons": reasons,
            "degradedReason": answer_reason or (reasons[0] if reasons else ""),
        }

    def enqueue(
        self,
        paper_ids: list[str],
        *,
        reindex: bool = False,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not self.available:
            raise RuntimeError(self.repository.last_error or "RAG 服务未启用")
        merged_payload = dict(payload or {})
        if reindex:
            merged_payload["force"] = True
        return self.repository.enqueue_jobs(
            paper_ids,
            job_type="index_document",
            payload=merged_payload,
            priority=50 if reindex else 100,
            max_attempts=self.config.job_max_attempts,
        )

    def delete_document(self, paper_id: str) -> dict[str, Any]:
        if not self.available:
            raise RuntimeError(self.repository.last_error or "RAG 服务未启用")
        indexer = RagIndexer(
            self.config,
            self.repository,
            downloader=PdfDownloader(self.config),
        )
        return indexer.delete_paper(paper_id)

    def status(self, paper_ids: list[str] | None = None) -> dict[str, Any]:
        if not self.repository.available:
            return {
                "enabled": self.config.enabled,
                "available": False,
                "reason": self.repository.last_error or "RAG 存储不可用",
                "embeddingProvider": self.config.effective_embedding_provider,
                "embeddingModel": self.config.embedding_identity,
                "embeddingDim": self.config.embedding_dim,
                "parser": self.config.parser,
                "rerankEnabled": bool(
                    self.config.rerank_enabled and self.config.rerank_base_url
                ),
                "rerankProvider": self.config.rerank_provider,
                "rerankModel": self.config.rerank_model,
                "summary": {
                    "totalPapers": len(paper_ids or []),
                    "documents": 0,
                    "counts": {"notIndexed": len(paper_ids or [])},
                },
                "jobs": {"counts": {}, "total": 0, "recent": []},
            }
        summary = self.repository.status_summary(paper_ids)
        jobs = self.repository.job_summary(paper_ids)
        return {
            "enabled": self.config.enabled,
            "available": True,
            "embeddingProvider": self.config.effective_embedding_provider,
            "embeddingModel": self.config.embedding_identity,
            "embeddingDim": self.config.embedding_dim,
            "parser": self.config.parser,
            "rerankEnabled": bool(
                self.config.rerank_enabled and self.config.rerank_base_url
            ),
            "rerankProvider": self.config.rerank_provider,
            "rerankModel": self.config.rerank_model,
            "summary": summary,
            "jobs": jobs,
        }


def create_rag_service(settings, repository: RagRepository | None = None) -> RagService:
    config = load_rag_config(settings)
    repo = repository or RagRepository(
        settings.database_url,
        embedding_dim=config.embedding_dim,
    )
    if config.enabled and settings.database_url and not repo.available:
        repo.ensure_schema()
    return RagService(config, repo)
