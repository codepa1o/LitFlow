from __future__ import annotations

import time
from typing import Any

import pytest

from app.auth import AuthenticationError, actor_from_authorization, issue_actor_token, verify_actor_token
from app.config import get_settings
from app.dataset import LiteratureDataset


SECRET = "test-literature-auth-secret-with-at-least-32-bytes"


def test_actor_token_round_trip_and_tamper_rejection() -> None:
    token = issue_actor_token(SECRET, "user-a", is_admin=False, now=1_000)

    actor = verify_actor_token(token, SECRET, now=1_010)

    assert actor.user_id == "user-a"
    assert actor.is_admin is False
    with pytest.raises(AuthenticationError):
        verify_actor_token(token + "tampered", SECRET, now=1_010)
    with pytest.raises(AuthenticationError):
        verify_actor_token(token, "different-secret", now=1_010)


def test_actor_token_rejects_expired_and_wrong_audience() -> None:
    token = issue_actor_token(SECRET, "user-a", now=1_000, ttl_seconds=30)

    with pytest.raises(AuthenticationError):
        verify_actor_token(token, SECRET, now=1_031)
    assert actor_from_authorization(f"Bearer {token}", SECRET, now=1_001).user_id == "user-a"
    with pytest.raises(AuthenticationError):
        actor_from_authorization("Basic abc", SECRET, now=1_001)


def test_user_dataset_isolated_and_evolution_derived_from_membership() -> None:
    settings = get_settings()
    paper = {
        "id": "p-a",
        "title": "Isolated Graph Learning",
        "abstract": "Graph learning for personalized recommendation.",
        "authors": "Alice",
        "citations": 10,
        "source": "OpenAlex",
        "url": "https://example.test/p-a",
        "year": 2025,
        "keywords": "graph learning",
        "venue": "TestConf",
        "subdomain": "大模型与自然语言处理",
        "topicId": 2,
        "membership": 0.9,
        "doi": "10.1000/isolated-a",
    }

    user_a = LiteratureDataset(
        settings,
        {"papers": [paper], "evolution": None, "deriveEvolution": True},
    )
    user_b = LiteratureDataset(
        settings,
        {"papers": [], "evolution": None, "deriveEvolution": True},
    )

    assert [item.id for item in user_a.papers] == ["p-a"]
    assert user_b.papers == []
    assert user_a.overview()["paperCount"] == 1
    assert user_b.overview()["paperCount"] == 0
    assert user_a.evolution["years"] == [2025]
    assert user_b.evolution == {"years": [], "series": []}


def test_live_search_membership_uses_owner(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.live_search as live_search_module
    from app.live_search import LivePaperSearchService

    class Repository:
        available = True

        def __init__(self) -> None:
            self.upsert_kwargs: dict[str, Any] = {}
            self.history: dict[str, Any] | None = None

        def upsert_papers(self, papers: list[dict[str, Any]], **kwargs: Any) -> dict[str, int]:
            self.upsert_kwargs = kwargs
            return {"inserted": 1, "updated": 0, "skipped": 0}

        def record_search(self, user_id: str, **kwargs: Any) -> None:
            self.history = {"user_id": user_id, **kwargs}

    repository = Repository()
    monkeypatch.setattr(
        live_search_module,
        "rebuild_derivatives",
        lambda settings, repo, *, user_id=None: {"revision": 7, "papers": 1},
    )
    service = LivePaperSearchService(
        get_settings(),
        repository,  # type: ignore[arg-type]
        source_fetcher=lambda *_: [
            {
                "title": "Owned Paper",
                "abstract": "A research paper.",
                "authors": ["A"],
                "year": 2025,
                "doi": "10.1000/owned",
                "citations": 3,
                "citations_known": True,
                "source": "OpenAlex",
                "source_id": "W1",
                "url": "https://example.test/w1",
            }
        ],
        today=__import__("datetime").date(2026, 12, 18),
    )

    result = service.search(
        query="owned",
        sources=["openalex"],
        from_year=2025,
        to_year=2025,
        user_id="user-a",
    )

    assert repository.upsert_kwargs["user_id"] == "user-a"
    assert repository.upsert_kwargs["added_via"] == "live_search"
    assert repository.upsert_kwargs["public_pool"] is False
    assert repository.history is not None
    assert repository.history["user_id"] == "user-a"
    assert result["persistence"]["libraryRevision"] == 7
