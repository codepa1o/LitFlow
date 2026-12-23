from __future__ import annotations

import argparse
import logging
import os
import signal
import time
from typing import Any

from .config import get_settings
from .rag.config import load_rag_config
from .rag.indexer import RagIndexer
from .rag.repository import RagRepository

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s - %(message)s",
)
logger = logging.getLogger(__name__)


def process_one_job(
    repository: RagRepository,
    indexer: RagIndexer,
    *,
    retry_base_seconds: float,
) -> dict[str, Any] | None:
    job = repository.claim_job()
    if job is None:
        return None
    logger.info(
        "Starting RAG job %s (%s) for paper %s attempt %s/%s",
        job.get("id"),
        job.get("jobType"),
        job.get("paperId"),
        job.get("attempts"),
        job.get("maxAttempts"),
    )
    try:
        result = indexer.process_job(job)
        repository.finish_job(str(job["id"]), result=result)
        logger.info(
            "RAG job %s finished: status=%s chunks=%s skipped=%s",
            job.get("id"),
            result.get("status"),
            result.get("chunks"),
            result.get("skipped"),
        )
        return result
    except Exception as exc:
        logger.exception("RAG job %s failed: %s", job.get("id"), exc)
        status = repository.fail_job(
            str(job["id"]),
            str(exc),
            retry_base_seconds=retry_base_seconds,
        )
        paper_id = str(job.get("paperId") or "")
        if paper_id and job.get("jobType") != "delete_document":
            document_status = "failed" if status == "failed" else "pending"
            try:
                repository.update_document(
                    paper_id,
                    status=document_status,
                    error=str(exc)[:3000],
                )
            except Exception:
                logger.warning("Failed to update document failure state for %s", paper_id)
        return {"jobId": job.get("id"), "status": status, "error": str(exc)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="LitFlow RAG indexing worker")
    parser.add_argument(
        "--once",
        action="store_true",
        help="只处理一个可领取任务后退出，便于测试和手动批处理",
    )
    args = parser.parse_args(argv)
    settings = get_settings()
    config = load_rag_config(settings)
    if not config.enabled:
        logger.info("RAG is disabled (RAG_ENABLED=false); worker exiting")
        return 0
    if not settings.database_url:
        logger.error("DATABASE_URL is required for litflow-rag-worker")
        return 1
    repository = RagRepository(
        settings.database_url,
        embedding_dim=config.embedding_dim,
    )
    if not repository.ensure_schema():
        logger.error("RAG PostgreSQL schema unavailable: %s", repository.last_error)
        return 1
    requeued = repository.requeue_stale_jobs()
    if requeued:
        logger.warning("Requeued %s interrupted RAG job(s)", requeued)
    indexer = RagIndexer(config, repository)

    if args.once:
        result = process_one_job(
            repository,
            indexer,
            retry_base_seconds=config.job_retry_base_seconds,
        )
        logger.info("RAG worker --once result: %s", result or "no job")
        return 0

    stopping = False

    def _stop(*_args: Any) -> None:
        nonlocal stopping
        stopping = True

    for signal_name in ("SIGINT", "SIGTERM"):
        if hasattr(signal, signal_name):
            try:
                signal.signal(getattr(signal, signal_name), _stop)
            except ValueError:
                pass

    logger.info(
        "RAG worker ready: parser=%s embedding=%s dim=%s poll=%.1fs",
        config.parser,
        config.embedding_identity,
        config.embedding_dim,
        config.job_poll_seconds,
    )
    try:
        while not stopping:
            try:
                processed = process_one_job(
                    repository,
                    indexer,
                    retry_base_seconds=config.job_retry_base_seconds,
                )
            except Exception as exc:
                logger.warning("Failed to poll RAG jobs: %s", exc)
                processed = None
            if processed is not None:
                continue
            time.sleep(config.job_poll_seconds)
    finally:
        logger.info("RAG worker stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
