from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..config import Settings


@dataclass(frozen=True)
class RagConfig:
    """RAG 运行参数快照，便于索引与查询使用同一套版本标识。"""

    enabled: bool
    parser: str
    vector_only: bool
    graph_extraction_enabled: bool
    storage_dir: Path
    embedding_provider: str
    embedding_base_url: str
    embedding_api_key: str
    embedding_model: str
    embedding_dim: int
    embedding_timeout_seconds: float
    rerank_enabled: bool
    rerank_base_url: str
    rerank_api_key: str
    rerank_model: str
    rerank_timeout_seconds: float
    chunk_tokens: int
    chunk_overlap: int
    top_k: int
    top_n: int
    max_file_mb: int
    max_pages: int
    parse_timeout_seconds: int
    download_timeout_seconds: float
    job_poll_seconds: float
    job_max_attempts: int
    job_retry_base_seconds: float
    allow_private_hosts: bool
    rerank_provider: str = "tei"

    @property
    def parser_version_key(self) -> str:
        return f"{self.parser}-v1"

    @property
    def effective_embedding_provider(self) -> str:
        provider = self.embedding_provider.strip().lower()
        if provider in {"hash", "local"}:
            return "hash"
        if provider == "dashscope":
            return "dashscope"
        if provider in {"openai", "openai-compatible", "openai_compatible"}:
            return "openai"
        if provider in {"http", "tei"}:
            return "http"
        if provider == "auto" and self.embedding_base_url:
            if "dashscope" in self.embedding_base_url.lower():
                return "dashscope"
            return "http"
        return "hash"

    @property
    def embedding_identity(self) -> str:
        if self.effective_embedding_provider == "hash":
            return f"hash-blake2b-{self.embedding_dim}"
        return self.embedding_model


def load_rag_config(settings: Settings) -> RagConfig:
    return RagConfig(
        enabled=settings.rag_enabled,
        parser=settings.rag_parser,
        vector_only=settings.rag_vector_only,
        graph_extraction_enabled=settings.rag_graph_extraction_enabled,
        storage_dir=settings.rag_storage_dir,
        embedding_provider=settings.rag_embedding_provider,
        embedding_base_url=settings.rag_embedding_base_url,
        embedding_api_key=settings.rag_embedding_api_key,
        embedding_model=settings.rag_embedding_model,
        embedding_dim=settings.rag_embedding_dim,
        embedding_timeout_seconds=settings.rag_embedding_timeout_seconds,
        rerank_enabled=settings.rag_rerank_enabled,
        rerank_provider=settings.rag_rerank_provider,
        rerank_base_url=settings.rag_rerank_base_url,
        rerank_api_key=settings.rag_rerank_api_key,
        rerank_model=settings.rag_rerank_model,
        rerank_timeout_seconds=settings.rag_rerank_timeout_seconds,
        chunk_tokens=settings.rag_chunk_tokens,
        chunk_overlap=settings.rag_chunk_overlap,
        top_k=settings.rag_top_k,
        top_n=settings.rag_top_n,
        max_file_mb=settings.rag_max_file_mb,
        max_pages=settings.rag_max_pages,
        parse_timeout_seconds=settings.rag_parse_timeout_seconds,
        download_timeout_seconds=settings.rag_download_timeout_seconds,
        job_poll_seconds=settings.rag_job_poll_seconds,
        job_max_attempts=settings.rag_job_max_attempts,
        job_retry_base_seconds=settings.rag_job_retry_base_seconds,
        allow_private_hosts=settings.rag_allow_private_hosts,
    )
