from __future__ import annotations

import argparse
import asyncio
import logging
import os
import signal
import time
from typing import Any

from .config import get_settings
from .research.citations import CitationEnricher
from .research.matrix import extract_matrix_cells
from .research.repository import ResearchRepository
from .survey import load_llm_config

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s - %(message)s",
)
logger = logging.getLogger(__name__)


def process_citation_job(
    repository: ResearchRepository,
    job: dict[str, Any],
) -> bool:
    exploration_id = str(job["id"])
    logger.info("Starting citation snowball exploration %s", exploration_id)
    enricher = CitationEnricher()
    try:
        limit_mode = str(job.get("limit_mode") or "limited")
        limit_per_seed = (
            None
            if limit_mode == "all"
            else int(job.get("limit_per_seed") or 15)
        )

        def save_progress(progress: dict[str, Any]) -> None:
            try:
                repository.update_citation_progress(exploration_id, progress)
            except Exception as exc:
                logger.warning(
                    "Failed to update citation progress for %s: %s",
                    exploration_id,
                    exc,
                )

        candidates, warnings = enricher.expand(
            seeds=list(job.get("seeds") or []),
            direction=str(job.get("direction") or "both"),
            limit_per_seed=limit_per_seed,
            year_from=job.get("year_from"),
            year_to=job.get("year_to"),
            source=str(job.get("source") or "auto"),
            on_progress=save_progress,
        )
        repository.complete_citation_exploration(
            exploration_id,
            candidates,
            warnings=warnings,
        )
        logger.info(
            "Citation exploration %s finished: candidates=%s warnings=%s",
            exploration_id,
            len(candidates),
            len(warnings),
        )
        return True
    except Exception as exc:
        logger.exception("Citation exploration %s failed: %s", exploration_id, exc)
        repository.fail_citation_exploration(exploration_id, str(exc))
        return True
    finally:
        enricher.close()


def process_matrix_job(
    repository: ResearchRepository,
    job: dict[str, Any],
    llm,
) -> bool:
    job_id = str(job["id"])
    project_id = str(job["project_id"])
    row_id = str(job["row_id"])
    project = job.get("project") or {}
    paper_id = str(project.get("job_paper_id") or "")
    paper_title = str(project.get("job_paper_title") or "")
    logger.info(
        "Starting evidence matrix job %s for project %s paper %s",
        job_id,
        project_id,
        paper_id,
    )
    try:
        chunks = repository.load_matrix_chunks(paper_id)
        if not chunks:
            repository.complete_matrix_job(
                project_id=project_id,
                row_id=row_id,
                job_id=job_id,
                cells=[],
                extractor_model=llm.model,
                no_evidence=True,
                error="论文尚未建立全文索引，请先在智能问答页建立索引后重试。",
            )
            logger.info("Matrix job %s has no evidence", job_id)
            return True
        columns = repository.get_matrix_columns(project_id)
        cells, model = asyncio.run(
            extract_matrix_cells(
                llm=llm,
                research_question=str(project.get("research_question") or ""),
                paper_title=paper_title,
                paper_id=paper_id,
                columns=columns,
                raw_chunks=chunks,
            )
        )
        repository.complete_matrix_job(
            project_id=project_id,
            row_id=row_id,
            job_id=job_id,
            cells=cells,
            extractor_model=model,
        )
        logger.info(
            "Matrix job %s finished: cells=%s model=%s",
            job_id,
            len(cells),
            model,
        )
        return True
    except Exception as exc:
        logger.exception("Matrix job %s failed: %s", job_id, exc)
        repository.fail_matrix_job(job, str(exc))
        return True


def process_one(
    repository: ResearchRepository,
    *,
    llm,
    last_kind: str,
) -> tuple[bool, str]:
    # 交替领取两类任务，避免同一时刻只有一个任务队列持续占用 Worker。
    order = (
        ("matrix", "citation")
        if last_kind == "citation"
        else ("citation", "matrix")
    )
    for kind in order:
        if kind == "citation":
            job = repository.claim_citation_exploration()
            if job is not None:
                return process_citation_job(repository, job), "citation"
        else:
            job = repository.claim_matrix_job()
            if job is not None:
                return process_matrix_job(repository, job, llm), "matrix"
    return False, last_kind


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="LitFlow research evidence worker")
    parser.add_argument(
        "--once",
        action="store_true",
        help="只处理一个可领取任务后退出，便于测试和手动批处理",
    )
    args = parser.parse_args(argv)
    settings = get_settings()
    if not settings.database_url:
        logger.error("DATABASE_URL is required for litflow-research-worker")
        return 1
    repository = ResearchRepository(settings.database_url)
    if not repository.ensure_schema():
        logger.error("Research PostgreSQL schema unavailable: %s", repository.last_error)
        return 1
    requeued = repository.requeue_interrupted_citation_explorations()
    requeued += repository.requeue_interrupted_matrix_jobs()
    if requeued:
        logger.warning("Requeued %s interrupted research job(s)", requeued)
    llm = load_llm_config(settings)
    if args.once:
        processed, kind = process_one(repository, llm=llm, last_kind="")
        logger.info(
            "Research worker --once result: %s",
            kind if processed else "no job",
        )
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

    poll_seconds = max(0.5, float(os.getenv("RESEARCH_WORKER_POLL_SECONDS", "2")))
    logger.info(
        "Research worker ready: llm=%s poll=%.1fs",
        llm.configured,
        poll_seconds,
    )
    last_kind = ""
    try:
        while not stopping:
            try:
                processed, last_kind = process_one(
                    repository,
                    llm=llm,
                    last_kind=last_kind,
                )
            except Exception as exc:
                logger.warning("Failed to poll research jobs: %s", exc)
                processed = False
            if processed:
                continue
            time.sleep(poll_seconds)
    finally:
        logger.info("Research worker stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
