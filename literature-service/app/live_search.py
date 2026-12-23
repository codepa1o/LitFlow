from __future__ import annotations

import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import date
from functools import partial
from typing import Any, Callable

from .config import Settings
from .database import LiteratureRepository, make_dedup_key
from .dataset import clean_text, normalize_key, safe_int
from .ingestion.http import RetryHttpClient
from .ingestion.models import normalize_raw_paper
from .ingestion.pipeline import rebuild_derivatives
from .ingestion.sources import create_source
from .rag.indexer import enqueue_rag_for_records
from .rag.repository import RagRepository

logger = logging.getLogger(__name__)

LIVE_SOURCES = ("openalex", "semantic_scholar", "arxiv")
SOURCE_ALIASES = {
    "openalex": "openalex",
    "semantic": "semantic_scholar",
    "semantic_scholar": "semantic_scholar",
    "semanticscholar": "semantic_scholar",
    "semantic scholar": "semantic_scholar",
    "s2": "semantic_scholar",
    "arxiv": "arxiv",
}
SOURCE_LABELS = {
    "openalex": "OpenAlex",
    "semantic_scholar": "Semantic Scholar",
    "arxiv": "arXiv",
}
SOURCE_AUTHORITY = {
    "openalex": 0,
    "semantic_scholar": 1,
    "arxiv": 2,
}
_ARXIV_RATE_LOCK = threading.Lock()
_ARXIV_NEXT_REQUEST_AT = 0.0


@dataclass
class _Candidate:
    source: str
    raw: dict[str, Any]
    record: dict[str, Any]


def normalize_live_sources(sources: list[str] | tuple[str, ...] | None) -> tuple[str, ...]:
    requested = sources or list(LIVE_SOURCES)
    normalized: list[str] = []
    for value in requested:
        if not isinstance(value, str):
            raise ValueError("sources must contain only source names")
        key = SOURCE_ALIASES.get(value.strip().lower().replace("-", "_"))
        if key is None:
            allowed = ", ".join(LIVE_SOURCES)
            raise ValueError(f"Unsupported live-search source '{value}'. Allowed: {allowed}")
        if key not in normalized:
            normalized.append(key)
    if not normalized:
        raise ValueError("At least one live-search source is required")
    return tuple(normalized)


def resolve_year_range(
    *,
    recent_years: int = 3,
    from_year: int | None = None,
    to_year: int | None = None,
    today: date | None = None,
) -> tuple[int, int]:
    if (from_year is None) != (to_year is None):
        raise ValueError("from_year and to_year must be provided together")
    if from_year is not None and to_year is not None:
        if from_year > to_year:
            raise ValueError("from_year must not be greater than to_year")
        if from_year < 1900 or to_year > 2100:
            raise ValueError("Year range must be between 1900 and 2100")
        return int(from_year), int(to_year)
    if recent_years < 1 or recent_years > 10:
        raise ValueError("recent_years must be between 1 and 10")
    current_year = (today or date.today()).year
    return current_year - recent_years + 1, current_year


def _remote_source_fetch(
    source: str,
    query: str,
    limit: int,
    from_year: int,
    to_year: int,
    *,
    settings: Settings,
) -> list[dict[str, Any]]:
    source_budget = max(0.5, settings.live_search_total_timeout_seconds - 2.0)
    deadline = time.monotonic() + source_budget
    if source == "arxiv":
        _reserve_arxiv_slot(
            settings.live_search_arxiv_min_interval_seconds,
            deadline,
        )
    adapter = create_source(source)
    http = RetryHttpClient(
        timeout=settings.live_search_http_timeout_seconds,
        max_retries=settings.live_search_max_attempts,
        backoff_seconds=settings.live_search_backoff_seconds,
        deadline_monotonic=deadline,
    )
    try:
        return adapter.fetch(
            http,
            query,
            limit,
            0,
            from_year=from_year,
            to_year=to_year,
        )
    finally:
        http.close()


def _reserve_arxiv_slot(min_interval_seconds: float, deadline: float) -> None:
    global _ARXIV_NEXT_REQUEST_AT
    if min_interval_seconds <= 0:
        return
    with _ARXIV_RATE_LOCK:
        now = time.monotonic()
        wait_seconds = max(0.0, _ARXIV_NEXT_REQUEST_AT - now)
        if wait_seconds:
            if now + wait_seconds >= deadline:
                raise TimeoutError(
                    "arXiv rate-limit wait would exceed the live-search time budget"
                )
            time.sleep(wait_seconds)
        _ARXIV_NEXT_REQUEST_AT = max(time.monotonic(), now) + min_interval_seconds


def _source_id(raw: dict[str, Any]) -> str:
    return clean_text(raw.get("source_id"))


def _identities(record: dict[str, Any], raw: dict[str, Any]) -> set[str]:
    identities: set[str] = set()
    doi = clean_text(record.get("doi")).lower()
    if doi:
        identities.add(f"doi:{doi}")
    arxiv_id = clean_text(raw.get("arxiv_id") or raw.get("source_id")).lower()
    if arxiv_id and str(raw.get("source") or "").lower() == "arxiv":
        canonical_arxiv_id = re.sub(r"v\d+$", "", arxiv_id)
        identities.add(f"arxiv:{canonical_arxiv_id}")
    title = normalize_key(record.get("title"))
    if title:
        identities.add(f"title:{title}|{record.get('year') or ''}")
    return identities


def _merge_group(candidates: list[_Candidate], selected_sources: tuple[str, ...]) -> tuple[dict[str, Any], dict[str, Any]]:
    ordered = sorted(candidates, key=lambda item: SOURCE_AUTHORITY[item.source])
    primary = ordered[0]
    merged = dict(primary.record)

    doi = next((clean_text(item.record.get("doi")) for item in ordered if item.record.get("doi")), "")
    pdf_url = next(
        (
            clean_text(item.record.get("pdf_url") or item.raw.get("pdf_url"))
            for item in ordered
            if clean_text(item.record.get("pdf_url") or item.raw.get("pdf_url")).startswith(
                ("http://", "https://")
            )
        ),
        "",
    )
    known_citations = [
        int(item.raw["citations"])
        for item in ordered
        if item.raw.get("citations_known", True)
        and isinstance(item.raw.get("citations"), int)
        and not isinstance(item.raw.get("citations"), bool)
    ]
    citations: int | None = max(known_citations) if known_citations else None
    sources = [name for name in selected_sources if any(item.source == name for item in ordered)]
    source_ids = {
        item.source: _source_id(item.raw)
        for item in ordered
        if _source_id(item.raw)
    }
    source_rows = [
        {
            "source": SOURCE_LABELS[item.source],
            "source_id": _source_id(item.raw),
            "citations": item.raw.get("citations") if item.raw.get("citations_known", True) else None,
            "pdf_url": clean_text(item.record.get("pdf_url") or item.raw.get("pdf_url")),
        }
        for item in ordered
    ]

    merged.update(
        {
            "doi": doi,
            "pdf_url": pdf_url,
            "citations": citations if citations is not None else 0,
            "citations_known": citations is not None,
            "source": SOURCE_LABELS[primary.source],
            "dedup_key": make_dedup_key(merged.get("title"), merged.get("year"), doi),
            "raw_payload": {
                **dict(primary.record.get("raw_payload") or {}),
                "live_search": {
                    "sources": sources,
                    "source_ids": source_ids,
                    "source_records": source_rows,
                    "citations_known": citations is not None,
                },
            },
        }
    )
    result = {
        "title": clean_text(merged.get("title")),
        "year": safe_int(merged.get("year")),
        "citations": citations,
        "doi": doi or None,
        "pdf_url": pdf_url or None,
        "sources": sources,
        "source_ids": source_ids,
        "url": clean_text(merged.get("url")) or None,
    }
    return merged, result


class LivePaperSearchService:
    def __init__(
        self,
        settings: Settings,
        repository: LiteratureRepository | None = None,
        rag_repository: RagRepository | None = None,
        *,
        source_fetcher: Callable[[str, str, int, int, int], list[dict[str, Any]]] | None = None,
        today: date | None = None,
    ) -> None:
        self.settings = settings
        self.repository = repository
        self.rag_repository = rag_repository
        self.source_fetcher = source_fetcher or partial(
            _remote_source_fetch,
            settings=settings,
        )
        self.today = today

    def search(
        self,
        *,
        query: str,
        sources: list[str] | None = None,
        recent_years: int = 3,
        from_year: int | None = None,
        to_year: int | None = None,
        limit_per_source: int = 5,
        max_results: int = 15,
        sort_by: str = "relevance",
        persist: bool = True,
        user_id: str | None = None,
        source_thread_id: str = "",
        source_run_id: str = "",
    ) -> dict[str, Any]:
        started_at = time.monotonic()
        cleaned_query = clean_text(query)
        if not cleaned_query or len(cleaned_query) > 500:
            raise ValueError("query must contain 1 to 500 characters")
        selected_sources = normalize_live_sources(sources)
        start_year, end_year = resolve_year_range(
            recent_years=recent_years,
            from_year=from_year,
            to_year=to_year,
            today=self.today,
        )
        if not 1 <= limit_per_source <= 50:
            raise ValueError("limit_per_source must be between 1 and 50")
        if not 1 <= max_results <= 100:
            raise ValueError("max_results must be between 1 and 100")
        if sort_by not in {"relevance", "citations"}:
            raise ValueError("sort_by must be relevance or citations")
        if persist and (
            self.repository is None
            or not getattr(self.repository, "available", False)
        ):
            raise RuntimeError("PostgreSQL repository is not available for persistence")

        raw_by_source: dict[str, list[dict[str, Any]]] = {}
        errors: dict[str, str] = {}
        fetch_budget = max(
            0.2,
            self.settings.live_search_total_timeout_seconds - (1.5 if persist else 0.25),
        )
        fetch_deadline = time.monotonic() + fetch_budget
        executor = ThreadPoolExecutor(max_workers=len(selected_sources))
        futures = {
            source: executor.submit(
                self.source_fetcher,
                source,
                cleaned_query,
                limit_per_source,
                start_year,
                end_year,
            )
            for source in selected_sources
        }
        try:
            wait(
                list(futures.values()),
                timeout=max(0.0, fetch_deadline - time.monotonic()),
            )
            for source in selected_sources:
                future = futures[source]
                if not future.done():
                    future.cancel()
                    message = f"timed out after {fetch_budget:.1f}s"
                    logger.warning("Live %s search %s", source, message)
                    errors[source] = message
                    continue
                try:
                    raw_by_source[source] = future.result()
                except Exception as exc:
                    logger.warning("Live %s search failed: %s", source, exc)
                    errors[source] = clean_text(str(exc))[:500] or exc.__class__.__name__
        finally:
            has_pending = any(not future.done() for future in futures.values())
            executor.shutdown(wait=not has_pending, cancel_futures=has_pending)

        groups: list[dict[str, Any]] = []
        filtered_out = 0
        for source in selected_sources:
            for raw in raw_by_source.get(source, []):
                record = normalize_raw_paper(raw, default_source=source)
                if record is None:
                    continue
                year = safe_int(record.get("year"))
                if year is None or year < start_year or year > end_year:
                    filtered_out += 1
                    continue
                candidate = _Candidate(source=source, raw=raw, record=record)
                identities = _identities(record, raw)
                target: dict[str, Any] | None = None
                for group in list(groups):
                    if identities & group["identities"]:
                        if target is None:
                            target = group
                            target["identities"].update(identities)
                        else:
                            target["candidates"].extend(group["candidates"])
                            target["identities"].update(group["identities"])
                            groups.remove(group)
                if target is None:
                    target = {"candidates": [], "identities": set(identities)}
                    groups.append(target)
                target["candidates"].append(candidate)

        merged_results: list[dict[str, Any]] = []
        for group in groups:
            merged, public = _merge_group(group["candidates"], selected_sources)
            merged_results.append({"record": merged, "public": public})

        if sort_by == "citations":
            merged_results.sort(
                key=lambda item: (
                    item["public"]["citations"] is None,
                    -(item["public"]["citations"] or 0),
                    -(item["public"]["year"] or 0),
                    str(item["public"]["title"]).lower(),
                )
            )
        selected = merged_results[:max_results]

        persistence: dict[str, Any] = {
            "requested": persist,
            "stored": False,
            "inserted": 0,
            "updated": 0,
            "skipped": 0,
            "datasetRevision": None,
        }
        if (
            persist
            and selected
            and time.monotonic() >= (
                started_at + self.settings.live_search_total_timeout_seconds
            )
        ):
            persistence["error"] = "skipped because the live-search time budget expired"
        elif persist and selected:
            stats = self.repository.upsert_papers(
                [item["record"] for item in selected],
                public_pool=not bool(user_id),
                **(
                    {
                        "user_id": user_id,
                        "added_via": "live_search",
                        "source_query": cleaned_query,
                        "source_thread_id": source_thread_id,
                        "source_run_id": source_run_id,
                    }
                    if user_id
                    else {}
                ),
            )
            derivative = (
                rebuild_derivatives(self.settings, self.repository, user_id=user_id)
                if user_id
                else rebuild_derivatives(self.settings, self.repository)
            )
            persistence.update(
                {
                    "stored": True,
                    "inserted": stats.get("inserted", 0),
                    "updated": stats.get("updated", 0),
                    "skipped": stats.get("skipped", 0),
                    "datasetRevision": derivative.get("revision"),
                }
            )
            rag_enqueue = enqueue_rag_for_records(
                self.settings,
                [item["record"] for item in selected],
                rag_repository=self.rag_repository,
            )
            if rag_enqueue.get("enabled"):
                persistence["rag"] = rag_enqueue
            if user_id:
                persistence["libraryRevision"] = derivative.get("revision")
        if user_id and self.repository is not None:
            record_search = getattr(self.repository, "record_search", None)
            if callable(record_search):
                try:
                    record_search(
                        user_id,
                        query=cleaned_query,
                        sources=list(selected_sources),
                        year_from=start_year,
                        year_to=end_year,
                        result_count=len(selected),
                        inserted=persistence.get("inserted", 0),
                        updated=persistence.get("updated", 0),
                        persisted=bool(persistence.get("stored")),
                    )
                except Exception as exc:
                    logger.warning("Failed to record live-search history: %s", exc)

        result = {
            "query": cleaned_query,
            "sourcesRequested": list(selected_sources),
            "sourcesUsed": [name for name in selected_sources if name not in errors],
            "yearRange": {
                "fromYear": start_year,
                "toYear": end_year,
                "recentYears": end_year - start_year + 1,
            },
            "sortBy": sort_by,
            "total": len(selected),
            "filteredOutOfRange": filtered_out,
            "items": [item["public"] for item in selected],
            "errors": errors,
            "persistence": persistence,
        }
        logger.info(
            "Live paper search completed in %.2fs: %s requested, %s returned, errors=%s",
            time.monotonic() - started_at,
            ",".join(selected_sources),
            len(selected),
            ",".join(sorted(errors)) or "none",
        )
        return result
