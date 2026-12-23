from __future__ import annotations

import hashlib
import logging
import signal
import threading
from pathlib import Path
from typing import Any

from ..config import Settings
from ..database import make_dedup_key
from .chunker import split_blocks
from .config import RagConfig
from .downloader import DownloadError, PdfDownloader
from .embedding import EmbeddingClient
from .models import ParsedBlock, RagJob
from .parser import DocumentParser
from .repository import RagRepository

logger = logging.getLogger(__name__)


def _parse_local_document(
    parser: DocumentParser,
    path: Path,
    *,
    timeout_seconds: int,
) -> Any:
    use_alarm = (
        hasattr(signal, "SIGALRM")
        and hasattr(signal, "setitimer")
        and threading.current_thread() is threading.main_thread()
        and timeout_seconds > 0
    )
    if not use_alarm:
        return (
            parser.parse_text_file(path)
            if path.suffix.lower() in {".txt", ".md"}
            else parser.parse_pdf(path)
        )

    def _timeout(_signum: int, _frame: Any) -> None:
        raise TimeoutError(f"document parsing exceeded {timeout_seconds}s")

    previous_handler = signal.getsignal(signal.SIGALRM)
    signal.signal(signal.SIGALRM, _timeout)
    signal.setitimer(signal.ITIMER_REAL, float(timeout_seconds))
    try:
        return (
            parser.parse_text_file(path)
            if path.suffix.lower() in {".txt", ".md"}
            else parser.parse_pdf(path)
        )
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0.0)
        signal.signal(signal.SIGALRM, previous_handler)


def resolve_paper_id(record: dict[str, Any]) -> str:
    explicit = str(record.get("id") or "").strip()
    if explicit:
        return explicit
    dedup_key = str(record.get("dedup_key") or make_dedup_key(
        str(record.get("title") or ""),
        record.get("year"),
        record.get("doi"),
    ))
    return "p-" + hashlib.sha1(dedup_key.encode("utf-8")).hexdigest()[:12]


def enqueue_rag_for_records(
    settings: Settings,
    records: list[dict[str, Any]],
    *,
    document_owner_user_id: str | None = None,
    rag_repository: RagRepository | None = None,
) -> dict[str, Any]:
    if not settings.rag_enabled:
        return {"enabled": False, "queued": 0, "existing": 0, "jobIds": []}
    repository = rag_repository or RagRepository(
        settings.database_url,
        embedding_dim=settings.rag_embedding_dim,
    )
    if not repository.available and not repository.ensure_schema():
        return {
            "enabled": True,
            "queued": 0,
            "existing": 0,
            "jobIds": [],
            "error": repository.last_error or "RAG storage unavailable",
        }
    paper_ids = [resolve_paper_id(record) for record in records if record.get("title")]
    if not paper_ids:
        return {"enabled": True, "queued": 0, "existing": 0, "jobIds": []}
    try:
        result = repository.enqueue_jobs(
            paper_ids,
            job_type="index_document",
            payload=(
                {"ownerUserId": document_owner_user_id}
                if document_owner_user_id
                else {}
            ),
            max_attempts=settings.rag_job_max_attempts,
        )
        return {"enabled": True, **result}
    except Exception as exc:
        logger.warning("Failed to enqueue RAG indexing jobs: %s", exc)
        return {
            "enabled": True,
            "queued": 0,
            "existing": 0,
            "jobIds": [],
            "error": str(exc),
        }


class RagIndexer:
    def __init__(
        self,
        config: RagConfig,
        repository: RagRepository,
        *,
        parser: DocumentParser | None = None,
        downloader: PdfDownloader | None = None,
        embedder: EmbeddingClient | None = None,
    ) -> None:
        self.config = config
        self.repository = repository
        self.parser = parser or DocumentParser(config)
        self.downloader = downloader or PdfDownloader(config)
        self.embedder = embedder or EmbeddingClient(config)

    def process_job(self, job: RagJob | dict[str, Any]) -> dict[str, Any]:
        if isinstance(job, dict):
            job = RagJob.from_row(
                {
                    "id": job.get("id"),
                    "paperId": job.get("paperId") or job.get("paper_id"),
                    "jobType": job.get("jobType") or job.get("job_type"),
                    "status": job.get("status"),
                    "payload": job.get("payload") or {},
                    "priority": job.get("priority"),
                    "attempts": job.get("attempts"),
                    "maxAttempts": job.get("maxAttempts") or job.get("max_attempts"),
                    "error": job.get("error") or "",
                }
            )
        if job.job_type == "delete_document":
            return self.delete_paper(job.paper_id)
        return self.index_paper(
            job.paper_id,
            force=job.job_type == "reindex_document" or bool(job.payload.get("force")),
            payload=job.payload,
        )

    def delete_paper(self, paper_id: str) -> dict[str, Any]:
        document = self.repository.get_document(paper_id)
        storage_path = str((document or {}).get("storage_path") or "")
        self.repository.delete_document(paper_id)
        deleted_file = self.downloader.delete_stored_file(storage_path)
        return {
            "paperId": paper_id,
            "deleted": True,
            "deletedFile": deleted_file,
        }

    def _fallback_blocks(self, paper: dict[str, Any]) -> tuple[ParsedBlock, ...]:
        title = str(paper.get("title") or "").strip()
        abstract = str(paper.get("abstract") or "").strip()
        content = title
        if abstract:
            content = f"{title}\n\nAbstract: {abstract}" if title else abstract
        if not content.strip():
            raise ValueError("论文缺少标题和摘要，无法建立降级索引")
        return (
            ParsedBlock(
                text=content,
                page_start=None,
                page_end=None,
                section="Abstract",
                block_type="abstract",
            ),
        )

    def index_paper(
        self,
        paper_id: str,
        *,
        force: bool = False,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        payload = payload or {}
        paper = self.repository.get_paper_source(paper_id)
        if paper is None:
            raise ValueError(f"论文不存在：{paper_id}")
        existing = self.repository.get_document(paper_id)
        owner_user_id = (
            payload.get("ownerUserId")
            or payload.get("owner_user_id")
            or (existing or {}).get("owner_user_id")
        )
        paper_content_hash = str(paper.get("content_hash") or "").strip()
        if not paper_content_hash:
            source_basis = f"{paper.get('title') or ''}|{paper.get('abstract') or ''}"
            paper_content_hash = hashlib.sha256(source_basis.encode("utf-8")).hexdigest()
        if (
            existing
            and not force
            and existing.get("status") == "indexed"
            and str(existing.get("embedding_model") or "") == self.embedder.model
            and str(existing.get("content_hash") or "") == paper_content_hash
            and (
                str(existing.get("source_type") or "") != "abstract_fallback"
                or not str(paper.get("pdf_url") or "").strip()
            )
        ):
            return {
                "paperId": paper_id,
                "skipped": True,
                "status": "indexed",
                "chunks": 0,
            }

        self.repository.update_document(
            paper_id,
            status="pending",
            error="",
            owner_user_id=owner_user_id,
        )
        pdf_path: Path | None = None
        storage_path = str(
            payload.get("storage_path")
            or (existing or {}).get("storage_path")
            or ""
        ).strip()
        sha256 = ""
        source_type = "abstract_fallback"
        source_url = str(paper.get("pdf_url") or "").strip()
        download_error = ""
        parse_error = ""

        if storage_path:
            pdf_path = self.downloader.resolve_stored_path(storage_path)
            if pdf_path is None:
                raise ValueError("待索引的本地 PDF 不存在或路径非法")
            source_type = "upload"
            sha256 = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
        elif source_url:
            try:
                self.repository.update_document(
                    paper_id,
                    status="downloading",
                    error="",
                    source_url=source_url,
                )
                downloaded = self.downloader.download(paper_id, source_url)
                pdf_path = downloaded.path
                storage_path = downloaded.relative_path
                sha256 = downloaded.sha256
                source_type = "open_access_pdf"
            except (DownloadError, Exception) as exc:
                download_error = str(exc)
                logger.info(
                    "PDF download failed for %s, falling back to abstract: %s",
                    paper_id,
                    exc,
                )

        parsed = None
        blocks: tuple[ParsedBlock, ...] = ()
        parser_name = "abstract_fallback"
        parser_version = ""
        page_count = 0
        if pdf_path is not None:
            try:
                self.repository.update_document(
                    paper_id,
                    status="parsing",
                    error="",
                    storage_path=storage_path,
                    sha256=sha256,
                    source_type=source_type,
                )
                parsed = _parse_local_document(
                    self.parser,
                    pdf_path,
                    timeout_seconds=self.config.parse_timeout_seconds,
                )
                blocks = parsed.blocks
                parser_name = parsed.parser
                parser_version = parsed.parser_version
                page_count = parsed.page_count
                if not blocks:
                    raise ValueError("解析结果没有可索引文本")
            except Exception as exc:
                parse_error = str(exc)
                logger.warning(
                    "Document parse failed for %s, falling back to abstract: %s",
                    paper_id,
                    exc,
                )
                blocks = ()
        fallback_reason = parse_error or download_error
        if not blocks:
            blocks = self._fallback_blocks(paper)
            source_type = "abstract_fallback"
            parser_name = "abstract_fallback"
            parser_version = ""
            page_count = 0

        self.repository.update_document(
            paper_id,
            status="indexing",
            error="",
        )
        chunks = split_blocks(
            blocks,
            max_tokens=self.config.chunk_tokens,
            overlap_tokens=self.config.chunk_overlap,
        )
        if not chunks:
            raise ValueError("文档切块结果为空")
        title = str(paper.get("title") or "").strip()
        embedding_inputs: list[str] = []
        for chunk in chunks:
            header_parts = [f"Title: {title}" if title else ""]
            if chunk.section:
                header_parts.append(f"Section: {chunk.section}")
            if chunk.subsection:
                header_parts.append(f"Subsection: {chunk.subsection}")
            header = "\n".join(part for part in header_parts if part)
            embedding_inputs.append(f"{header}\n{chunk.content}".strip())
        embeddings = self.embedder.embed(embedding_inputs)
        fallback_hash = hashlib.sha256(
            "\n".join(part.text for part in blocks).encode("utf-8")
        ).hexdigest()
        stored_chunks = self.repository.replace_document_chunks(
            paper_id,
            document_fields={
                "owner_user_id": owner_user_id,
                "source_type": source_type,
                "source_url": source_url,
            "storage_path": storage_path,
                "sha256": sha256,
                "content_hash": paper_content_hash,
                "parser": parser_name,
                "parser_version": parser_version,
                "error": "",
            },
            chunks=chunks,
            embeddings=embeddings,
            embedding_model=self.embedder.model,
            embedding_dim=self.embedder.dim,
        )
        return {
            "paperId": paper_id,
            "skipped": False,
            "status": "indexed",
            "chunks": stored_chunks,
            "pages": page_count,
            "parser": parser_name,
            "sourceType": source_type,
            "fallback": bool(fallback_reason),
            "fallbackReason": fallback_reason[:500],
            "contentHash": paper_content_hash,
            "fallbackHash": fallback_hash,
        }
