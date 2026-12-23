from __future__ import annotations

import logging
import os
import re
import signal
import time
from pathlib import Path
from typing import Any

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from .config import Settings, get_settings
from .database import LiteratureRepository
from .dataset import LiteratureDataset
from .graph import GraphStore
from .ingestion.pipeline import (
    IngestionPipeline,
    default_ingest_params,
    rebuild_derivatives,
)
from .processing.exports import export_all
from .rag.repository import RagRepository

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s - %(message)s",
)
logger = logging.getLogger(__name__)


def seed_database_if_needed(settings: Settings, repository: LiteratureRepository) -> None:
    if not repository.available or repository.count_papers() > 0:
        return
    if not settings.papers_path.is_file():
        logger.warning("No seed dataset at %s; database remains empty", settings.papers_path)
        return
    dataset = LiteratureDataset(settings)
    repository.seed_from_dataset(dataset)
    repository.update_topics_and_evolution(dataset)
    revision = repository.bump_revision()
    logger.info("Seeded PostgreSQL with %s papers (revision=%s)", len(dataset.papers), revision)


def execute_run(
    settings: Settings,
    repository: LiteratureRepository,
    run: dict[str, Any],
    *,
    rag_repository: RagRepository | None = None,
) -> None:
    run_id = str(run["id"])
    kind = str(run.get("kind") or "ingest")
    owner_user_id = run.get("ownerUserId")
    logger.info("Starting job %s (%s)", run_id, kind)
    try:
        if kind == "rebuild_index":
            if owner_user_id:
                result = rebuild_derivatives(
                    settings,
                    repository,
                    user_id=str(owner_user_id),
                )
            else:
                result = rebuild_derivatives(settings, repository)
            repository.update_run(
                run_id,
                status="succeeded",
                fetched=result.get("papers", 0),
                inserted=0,
                updated=0,
                skipped=0,
                error="",
                finished_at=True,
            )
        elif kind == "rebuild_graph":
            if settings.isolation_enabled:
                if owner_user_id:
                    repository.bump_user_revision(str(owner_user_id))
                ok = True
                graph_error = ""
            else:
                snapshot = repository.load_snapshot()
                dataset = LiteratureDataset(settings, snapshot=snapshot)
                graph = GraphStore(settings, dataset)
                try:
                    ok = graph.connect_and_sync(force=True)
                finally:
                    graph.close()
                graph_error = "" if ok else graph.last_error
            repository.update_run(
                run_id,
                status="succeeded" if ok else "failed",
                error=graph_error,
                finished_at=True,
            )
        elif kind == "export":
            if settings.isolation_enabled and not owner_user_id:
                raise RuntimeError("User-scoped export requires an owning user")
            snapshot = (
                repository.load_user_snapshot(str(owner_user_id))
                if owner_user_id
                else repository.load_snapshot()
            )
            dataset = LiteratureDataset(settings, snapshot=snapshot)
            output_dir: Path = settings.export_dir
            if owner_user_id:
                safe_user_id = re.sub(r"[^A-Za-z0-9_.-]", "_", str(owner_user_id))[:120]
                output_dir = output_dir / "users" / safe_user_id
            result = export_all(dataset, output_dir)
            repository.update_run(
                run_id,
                status="succeeded",
                fetched=result.get("papers", 0),
                inserted=0,
                updated=0,
                skipped=0,
                error="",
                finished_at=True,
            )
        else:
            params = run.get("params") or {}
            sources = run.get("sources") or params.get("sources") or None
            queries = run.get("queries") or params.get("queries") or None
            pipeline = IngestionPipeline(
                settings,
                repository=repository,
                rag_repository=rag_repository,
            )
            result = pipeline.run(
                sources=list(sources) if sources else None,
                queries=list(queries) if queries else None,
                per_query_limit=params.get("per_query_limit"),
                max_results=params.get("max_results"),
                user_id=str(owner_user_id) if owner_user_id else None,
                source_run_id=run_id,
            )
            errors = result.get("errors") or []
            status = "failed" if result.get("fetched", 0) == 0 and errors else "succeeded"
            repository.update_run(
                run_id,
                status=status,
                fetched=result.get("fetched", 0),
                inserted=result.get("inserted", 0),
                updated=result.get("updated", 0),
                skipped=result.get("skipped", 0),
                error="; ".join(errors)[:4000],
                finished_at=True,
            )
        logger.info("Job %s finished (%s)", run_id, kind)
    except Exception as exc:
        logger.exception("Job %s failed: %s", run_id, exc)
        repository.update_run(
            run_id,
            status="failed",
            error=str(exc)[:4000],
            finished_at=True,
        )


def enqueue_scheduled_run(settings: Settings, repository: LiteratureRepository) -> None:
    if not repository.available:
        return
    if repository.has_scheduled_run_today():
        logger.info("Scheduled ingest already exists for today; skipping")
        return
    params = default_ingest_params(settings)
    run_id = repository.enqueue_run(
        kind="ingest",
        trigger="schedule",
        sources=params["sources"],
        queries=params["queries"],
        params={
            "per_query_limit": params["per_query_limit"],
            "max_results": params["max_results"],
        },
    )
    logger.info("Scheduled ingest queued: %s", run_id)


def main() -> int:
    settings = get_settings()
    if not settings.database_url:
        logger.error("DATABASE_URL is required for litflow-worker")
        return 1
    repository = LiteratureRepository(settings.database_url)
    if not repository.ensure_schema():
        logger.error("PostgreSQL unavailable: %s", repository.last_error)
        return 1
    seed_database_if_needed(settings, repository)
    rag_repository = RagRepository(
        settings.database_url,
        embedding_dim=settings.rag_embedding_dim,
    )
    if settings.rag_enabled and repository.available:
        rag_repository.ensure_schema()
    requeued = repository.requeue_stale_runs()
    if requeued:
        logger.warning("Requeued %s interrupted job(s)", requeued)

    scheduler: BackgroundScheduler | None = None
    if settings.ingest_enabled:
        scheduler = BackgroundScheduler(timezone="Asia/Shanghai")
        scheduler.add_job(
            enqueue_scheduled_run,
            trigger=CronTrigger(
                hour=settings.ingest_schedule_hour,
                minute=settings.ingest_schedule_minute,
            ),
            args=[settings, repository],
            id="litflow-daily-ingest",
            replace_existing=True,
            max_instances=1,
        )
        scheduler.start()
        logger.info(
            "Scheduler started: daily ingest at %02d:%02d Asia/Shanghai",
            settings.ingest_schedule_hour,
            settings.ingest_schedule_minute,
        )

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

    poll_seconds = max(0.5, float(os.getenv("WORKER_POLL_SECONDS", "3")))
    logger.info("Worker polling every %.1fs", poll_seconds)
    try:
        while not stopping:
            try:
                run = repository.claim_next_queued_run()
            except Exception as exc:
                logger.warning("Failed to poll queued jobs: %s", exc)
                run = None
            if run is not None:
                execute_run(
                    settings,
                    repository,
                    run,
                    rag_repository=rag_repository,
                )
                continue
            time.sleep(poll_seconds)
    finally:
        if scheduler is not None:
            scheduler.shutdown(wait=False)
        logger.info("Worker stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
