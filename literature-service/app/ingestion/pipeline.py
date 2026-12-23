from __future__ import annotations

import logging
import time
from typing import Any

from ..config import Settings
from ..database import LiteratureRepository
from ..dataset import LiteratureDataset, normalize_key
from ..processing.snapshot import write_dataset_files
from ..rag.indexer import enqueue_rag_for_records
from ..rag.repository import RagRepository
from .http import RetryHttpClient
from .models import export_paper_dict, normalize_raw_paper
from .sources import SourceAdapter, create_source
from .topics import passes_corpus_filter

logger = logging.getLogger(__name__)

DEFAULT_QUERIES: tuple[str, ...] = (
    "deep learning neural network",
    "natural language processing large language model",
    "computer vision multimodal",
    "reinforcement learning autonomous agent",
    "graph neural network knowledge graph",
    "ai safety trustworthy computing",
    "distributed edge computing",
    "software engineering intelligent development",
)


def rebuild_derivatives(
    settings: Settings,
    repository: LiteratureRepository,
    *,
    user_id: str | None = None,
) -> dict[str, Any]:
    if user_id:
        return {
            "revision": repository.get_user_revision(user_id),
            "papers": repository.count_user_papers(user_id),
            "userId": user_id,
        }
    snapshot = repository.load_snapshot()
    dataset = LiteratureDataset(settings, snapshot=snapshot)
    repository.update_topics_and_evolution(dataset)
    revision = repository.bump_revision()
    return {"revision": revision, "papers": len(dataset.papers)}


class IngestionPipeline:
    def __init__(
        self,
        settings: Settings,
        *,
        repository: LiteratureRepository | None = None,
        rag_repository: RagRepository | None = None,
        sources_override: dict[str, SourceAdapter] | None = None,
        http: RetryHttpClient | None = None,
        sleep=time.sleep,
    ) -> None:
        self.settings = settings
        self.repository = repository
        self.rag_repository = rag_repository
        self.sources_override = sources_override or {}
        self._owns_http = http is None
        self.http = http or RetryHttpClient()
        self.sleep = sleep

    def run(
        self,
        *,
        sources: list[str] | None = None,
        queries: list[str] | None = None,
        per_query_limit: int | None = None,
        max_results: int | None = None,
        user_id: str | None = None,
        source_run_id: str = "",
    ) -> dict[str, Any]:
        source_names = [
            item.strip().lower()
            for item in (sources or list(self.settings.ingest_sources))
            if item.strip()
        ] or ["arxiv", "openalex", "crossref"]
        query_list = [item.strip() for item in (queries or list(self.settings.ingest_queries) or DEFAULT_QUERIES) if item.strip()]
        limit_per_query = max(1, int(per_query_limit or self.settings.ingest_per_query_limit))
        max_total = max(1, int(max_results or self.settings.ingest_max_results))
        fetched = 0
        skipped = 0
        errors: list[str] = []
        raw_records: dict[str, dict[str, Any]] = {}
        source_summary: dict[str, dict[str, Any]] = {}
        try:
            for source_name in source_names:
                adapter = self.sources_override.get(source_name)
                if adapter is None:
                    try:
                        adapter = create_source(source_name)
                    except Exception as exc:
                        errors.append(f"{source_name}: {exc}")
                        if self.repository is not None:
                            self.repository.set_source_state(
                                source_name,
                                status="failed",
                                error=str(exc),
                            )
                        continue
                source_fetched = 0
                source_errors: list[str] = []
                for query in query_list:
                    if fetched >= max_total or source_fetched >= max_total:
                        break
                    remaining = max_total - fetched
                    request_limit = min(limit_per_query, remaining)
                    try:
                        items = adapter.fetch(self.http, query, request_limit, 0)
                    except Exception as exc:
                        message = f"{source_name} query '{query}' failed: {exc}"
                        logger.warning(message)
                        source_errors.append(message)
                        errors.append(message)
                        continue
                    fetched += len(items)
                    source_fetched += len(items)
                    for item in items:
                        record = normalize_raw_paper(item, default_source=adapter.name)
                        if record is None:
                            skipped += 1
                            continue
                        if not passes_corpus_filter(
                            title=record["title"],
                            abstract=record["abstract"],
                            keywords=record["keywords_json"],
                            source=record["source"],
                            url=record["url"],
                        ):
                            skipped += 1
                            continue
                        key = record["dedup_key"]
                        if key in raw_records:
                            skipped += 1
                            continue
                        raw_records[key] = record
                    if self.sleep is not None and getattr(adapter, "sleep_seconds", 0) > 0:
                        self.sleep(min(float(adapter.sleep_seconds), 5.0))
                source_summary[source_name] = {
                    "fetched": source_fetched,
                    "errors": len(source_errors),
                }
                if self.repository is not None:
                    self.repository.set_source_state(
                        source_name,
                        status="failed" if source_errors else "ok",
                        error="; ".join(source_errors)[:1000],
                        metadata={
                            "fetched": source_fetched,
                            "queries": len(query_list),
                        },
                    )
            records = list(raw_records.values())
            if self.repository is not None and self.repository.available:
                persisted = self.repository.upsert_papers(
                    records,
                    public_pool=not bool(user_id),
                    **(
                        {
                            "user_id": user_id,
                            "added_via": "ingest",
                            "source_run_id": source_run_id,
                        }
                        if user_id
                        else {}
                    ),
                )
                derivative = (
                    rebuild_derivatives(
                        self.settings,
                        self.repository,
                        user_id=user_id,
                    )
                    if user_id
                    else rebuild_derivatives(self.settings, self.repository)
                )
                inserted = persisted["inserted"]
                updated = persisted["updated"]
                skipped += persisted["skipped"]
                rag_enqueue = enqueue_rag_for_records(
                    self.settings,
                    records,
                    rag_repository=self.rag_repository,
                )
            else:
                inserted, updated, file_stats = self._persist_files(records)
                skipped += file_stats.get("skipped", 0)
                derivative = {}
                rag_enqueue = {"enabled": False, "queued": 0, "existing": 0, "jobIds": []}
            return {
                "fetched": fetched,
                "inserted": inserted,
                "updated": updated,
                "skipped": skipped,
                "errors": errors,
                "sources": source_summary,
                "derivative": derivative,
                "rag": rag_enqueue,
            }
        finally:
            if self._owns_http:
                self.http.close()

    def _persist_files(self, records: list[dict[str, Any]]) -> tuple[int, int, dict[str, int]]:
        existing_papers: list[dict[str, Any]] = []
        existing_keys: set[str] = set()
        papers_path = self.settings.data_dir / "datasets" / "papers_dataset.json"
        if papers_path.is_file():
            existing_dataset = LiteratureDataset(self.settings)
            for paper in existing_dataset.papers:
                existing_keys.add(f"{normalize_key(paper.title)}|{paper.year or ''}")
                existing_papers.append(
                    {
                        **export_paper_dict(
                            {
                                "title": paper.title,
                                "abstract": paper.abstract,
                                "authors": paper.authors,
                                "citations": paper.citations,
                                "source": paper.source,
                                "url": paper.url,
                                "year": paper.year,
                                "affiliation": paper.affiliation,
                                "keywords": paper.keywords,
                                "author_relation_notes": paper.author_relation_notes,
                                "venue": paper.venue,
                                "subdomain": paper.subdomain or paper.topic_name,
                                "doi": paper.doi,
                            }
                        ),
                        "id": paper.id,
                        "topicId": paper.topic_id,
                        "membership": paper.membership,
                    }
                )
        inserted = 0
        updated = 0
        merged_by_key: dict[str, dict[str, Any]] = {
            f"{normalize_key(item.get('title', ''))}|{item.get('year') or ''}": item
            for item in existing_papers
        }
        for record in records:
            key = f"{normalize_key(record['title'])}|{record.get('year') or ''}"
            item = {
                **export_paper_dict(record),
                "topicId": record.get("topic_id"),
                "membership": record.get("membership"),
            }
            if key in merged_by_key:
                updated += 1
            else:
                inserted += 1
            merged_by_key[key] = item
        snapshot = {"papers": list(merged_by_key.values()), "evolution": None}
        dataset = LiteratureDataset(self.settings, snapshot=snapshot)
        write_dataset_files(self.settings, dataset)
        return inserted, updated, {"skipped": 0}


def default_ingest_params(settings: Settings) -> dict[str, Any]:
    return {
        "sources": list(settings.ingest_sources),
        "queries": list(settings.ingest_queries),
        "per_query_limit": settings.ingest_per_query_limit,
        "max_results": settings.ingest_max_results,
    }
