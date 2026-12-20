from __future__ import annotations

import threading
import time
from dataclasses import replace
from datetime import date
from typing import Any

import pytest

from app.config import get_settings
from app.live_search import (
    LivePaperSearchService,
    normalize_live_sources,
    resolve_year_range,
)
import app.live_search as live_search_module


class FakeRepository:
    available = True

    def __init__(self) -> None:
        self.papers: list[dict[str, Any]] = []

    def upsert_papers(self, papers: list[dict[str, Any]], **kwargs: Any) -> dict[str, int]:
        self.papers = papers
        self.upsert_kwargs = kwargs
        return {"inserted": len(papers), "updated": 0, "skipped": 0}


def test_live_search_defaults_to_three_calendar_years() -> None:
    assert resolve_year_range(today=date(2026, 12, 17)) == (2024, 2026)
    assert resolve_year_range(
        from_year=2021,
        to_year=2023,
        today=date(2026, 12, 17),
    ) == (2021, 2023)
    with pytest.raises(ValueError):
        resolve_year_range(from_year=2024, today=date(2026, 12, 17))


def test_live_search_rejects_non_allowlisted_sources() -> None:
    assert normalize_live_sources(["OpenAlex", "S2", "arxiv", "openalex"]) == (
        "openalex",
        "semantic_scholar",
        "arxiv",
    )
    with pytest.raises(ValueError, match="Unsupported live-search source"):
        normalize_live_sources(["google_scholar"])


def test_live_search_filters_merges_and_persists(monkeypatch) -> None:
    calls: list[str] = []

    def fetch(source: str, query: str, limit: int, start: int, end: int):
        calls.append(source)
        if source == "openalex":
            return [
                {
                    "title": "GraphRAG for Scientific Discovery",
                    "abstract": "A graph retrieval augmented generation system.",
                    "authors": ["Alice"],
                    "year": 2025,
                    "doi": "https://doi.org/10.1/GRAPHRAG",
                    "citations": 12,
                    "citations_known": True,
                    "pdf_url": "https://oa.example/graphrag.pdf",
                    "source": "OpenAlex",
                    "source_id": "W1",
                    "url": "https://openalex.example/W1",
                },
                {
                    "title": "Old GraphRAG Paper",
                    "year": 2020,
                    "doi": "10.1/old",
                    "source": "OpenAlex",
                },
            ]
        if source == "semantic_scholar":
            return [
                {
                    "title": "GraphRAG for Scientific Discovery",
                    "abstract": "Graph-based retrieval.",
                    "authors": ["Alice", "Bob"],
                    "year": 2025,
                    "doi": "10.1/graphrag",
                    "citations": 15,
                    "citations_known": True,
                    "pdf_url": "",
                    "source": "Semantic Scholar",
                    "source_id": "S1",
                    "url": "https://s2.example/S1",
                }
            ]
        return [
            {
                "title": "GraphRAG for Scientific Discovery",
                "abstract": "Graph-based retrieval.",
                "authors": ["Alice"],
                "year": 2025,
                "doi": "",
                "citations": None,
                "citations_known": False,
                "pdf_url": "https://arxiv.org/pdf/2501.00001v2.pdf",
                "source": "arXiv",
                "source_id": "2501.00001v2",
                "arxiv_id": "2501.00001v2",
                "url": "https://arxiv.org/abs/2501.00001v2",
            }
        ]

    monkeypatch.setattr(
        live_search_module,
        "rebuild_derivatives",
        lambda settings, repository: {"revision": 41, "papers": 1},
    )
    repository = FakeRepository()
    service = LivePaperSearchService(
        get_settings(),
        repository,
        source_fetcher=fetch,
        today=date(2026, 12, 17),
    )
    result = service.search(
        query="GraphRAG",
        sources=["openalex", "semantic_scholar", "arxiv"],
        recent_years=3,
        limit_per_source=5,
        max_results=10,
        sort_by="citations",
        persist=True,
    )

    assert calls == ["openalex", "semantic_scholar", "arxiv"]
    assert result["yearRange"] == {"fromYear": 2024, "toYear": 2026, "recentYears": 3}
    assert result["filteredOutOfRange"] == 1
    assert result["total"] == 1
    item = result["items"][0]
    assert item["citations"] == 15
    assert item["doi"] == "10.1/graphrag"
    assert item["pdf_url"] == "https://oa.example/graphrag.pdf"
    assert item["sources"] == ["openalex", "semantic_scholar", "arxiv"]
    assert item["source_ids"] == {
        "openalex": "W1",
        "semantic_scholar": "S1",
        "arxiv": "2501.00001v2",
    }
    assert result["persistence"] == {
        "requested": True,
        "stored": True,
        "inserted": 1,
        "updated": 0,
        "skipped": 0,
        "datasetRevision": 41,
    }
    assert repository.upsert_kwargs["public_pool"] is True
    assert repository.papers[0]["pdf_url"] == "https://oa.example/graphrag.pdf"
    assert repository.papers[0]["raw_payload"]["live_search"]["sources"] == [
        "openalex",
        "semantic_scholar",
        "arxiv",
    ]


def test_live_search_returns_partial_results_without_cross_source_fallback() -> None:
    calls: list[str] = []

    def fetch(source: str, query: str, limit: int, start: int, end: int):
        calls.append(source)
        if source == "semantic_scholar":
            raise RuntimeError("429 rate limited")
        if source == "arxiv":
            return [
                {
                    "title": "Unknown Citation Paper",
                    "year": 2025,
                    "citations": None,
                    "citations_known": False,
                    "source": "arXiv",
                    "source_id": "2502.00001v1",
                    "arxiv_id": "2502.00001v1",
                    "pdf_url": "https://arxiv.org/pdf/2502.00001v1.pdf",
                }
            ]
        return [
            {
                "title": "Known Citation Paper",
                "year": 2024,
                "doi": "10.1/known",
                "citations": 5,
                "citations_known": True,
                "source": "OpenAlex",
                "source_id": "W2",
            }
        ]

    service = LivePaperSearchService(
        get_settings(),
        source_fetcher=fetch,
        today=date(2026, 12, 17),
    )
    result = service.search(
        query="retrieval",
        sources=["openalex", "semantic_scholar", "arxiv"],
        sort_by="citations",
        persist=False,
    )

    assert calls == ["openalex", "semantic_scholar", "arxiv"]
    assert result["sourcesUsed"] == ["openalex", "arxiv"]
    assert result["errors"] == {"semantic_scholar": "429 rate limited"}
    assert result["items"][0]["citations"] == 5
    assert result["items"][1]["citations"] is None
    assert result["persistence"]["stored"] is False


def test_live_search_requires_repository_when_persistence_requested() -> None:
    service = LivePaperSearchService(get_settings(), today=date(2026, 12, 17))
    with pytest.raises(RuntimeError, match="PostgreSQL repository is not available"):
        service.search(query="GraphRAG", persist=True)


def test_live_search_total_deadline_returns_completed_sources(monkeypatch) -> None:
    release = threading.Event()

    def fetch(source: str, query: str, limit: int, start: int, end: int):
        if source == "semantic_scholar":
            release.wait(2)
            return [
                {
                    "title": "Slow Semantic Scholar Paper",
                    "year": 2025,
                    "citations": 9,
                    "citations_known": True,
                    "source": "Semantic Scholar",
                    "source_id": "S-slow",
                }
            ]
        if source == "openalex":
            return [
                {
                    "title": "Fast OpenAlex Paper",
                    "year": 2025,
                    "citations": 4,
                    "citations_known": True,
                    "source": "OpenAlex",
                    "source_id": "W-fast",
                }
            ]
        return [
            {
                "title": "Fast arXiv Paper",
                "year": 2024,
                "citations": None,
                "citations_known": False,
                "source": "arXiv",
                "source_id": "2401.00001v1",
                "arxiv_id": "2401.00001v1",
            }
        ]

    monkeypatch.setattr(
        live_search_module,
        "rebuild_derivatives",
        lambda settings, repository: {"revision": 42, "papers": 2},
    )
    settings = replace(
        get_settings(),
        live_search_total_timeout_seconds=0.3,
    )
    repository = FakeRepository()
    service = LivePaperSearchService(
        settings,
        repository,
        source_fetcher=fetch,
        today=date(2026, 12, 17),
    )
    started = time.monotonic()
    try:
        result = service.search(
            query="GraphRAG",
            sources=["openalex", "semantic_scholar", "arxiv"],
            persist=True,
        )
    finally:
        release.set()
    elapsed = time.monotonic() - started

    assert elapsed < 1.0
    assert result["sourcesUsed"] == ["openalex", "arxiv"]
    assert result["errors"]["semantic_scholar"].startswith("timed out after")
    assert result["total"] == 2
    assert {paper["title"] for paper in repository.papers} == {
        "Fast OpenAlex Paper",
        "Fast arXiv Paper",
    }
    assert result["persistence"]["stored"] is True
    assert result["persistence"]["inserted"] == 2


def test_arxiv_rate_limit_wait_respects_deadline(monkeypatch) -> None:
    monkeypatch.setattr(
        live_search_module,
        "_ARXIV_NEXT_REQUEST_AT",
        time.monotonic() + 2.0,
    )
    with pytest.raises(TimeoutError, match="arXiv rate-limit wait"):
        live_search_module._reserve_arxiv_slot(3.0, time.monotonic() + 0.2)


def test_live_search_settings_come_from_environment(monkeypatch) -> None:
    monkeypatch.setenv("LIVE_SEARCH_HTTP_TIMEOUT_SECONDS", "6")
    monkeypatch.setenv("LIVE_SEARCH_TOTAL_TIMEOUT_SECONDS", "17")
    monkeypatch.setenv("LIVE_SEARCH_MAX_ATTEMPTS", "3")
    monkeypatch.setenv("LIVE_SEARCH_BACKOFF_SECONDS", "0.5")
    monkeypatch.setenv("LIVE_SEARCH_ARXIV_MIN_INTERVAL_SECONDS", "4")
    settings = get_settings()

    assert settings.live_search_http_timeout_seconds == 6.0
    assert settings.live_search_total_timeout_seconds == 17.0
    assert settings.live_search_max_attempts == 3
    assert settings.live_search_backoff_seconds == 0.5
    assert settings.live_search_arxiv_min_interval_seconds == 4.0
