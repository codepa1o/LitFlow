from __future__ import annotations

import json
import time
from dataclasses import replace
from pathlib import Path

import httpx
import pytest

from app.config import get_settings
from app.ingestion.http import RetryHttpClient
from app.ingestion.models import normalize_raw_paper
from app.ingestion.pipeline import IngestionPipeline
from app.ingestion.sources import (
    ArxivSource,
    FigshareSource,
    OpenAlexSource,
    PubMedSource,
    SemanticScholarSource,
    SourceAdapter,
    ZenodoSource,
)
from app.ingestion.topics import classify_paper, passes_corpus_filter


def test_classify_paper_recognizes_graph_topic() -> None:
    topic_id, membership = classify_paper(
        "Graph neural network for link prediction",
        "We study message passing and knowledge graph embeddings.",
        ["GNN", "knowledge graph"],
    )
    assert topic_id == 4
    assert 0.35 <= membership <= 1.0


def test_normalize_raw_paper_builds_dedup_and_topic() -> None:
    record = normalize_raw_paper(
        {
            "title": ' "Large Language Model for Code Generation"" ',
            "abstract": "A transformer based code generation model.",
            "authors": ["Alice", "Bob"],
            "keywords": ["LLM", "code generation"],
            "year": 2025,
            "doi": "https://doi.org/10.1000/ABC",
            "source": "arXiv",
        }
    )
    assert record is not None
    assert record["title"] == "Large Language Model for Code Generation"
    assert record["doi"] == "10.1000/abc"
    assert record["dedup_key"] == "doi:10.1000/abc"
    assert record["topic_id"] == 1
    assert record["authors"] == "Alice; Bob"


class FakeSource(SourceAdapter):
    name = "fake"
    sleep_seconds = 0.0

    def fetch(self, http, query, limit, offset=0):
        return [
            {
                "title": "Graph neural network for link prediction",
                "abstract": "Knowledge graph and GNN message passing.",
                "authors": ["Alice"],
                "keywords": ["GNN", "link prediction"],
                "year": 2024,
                "doi": "10.1/gnn",
                "source": "Fake",
            },
            {
                "title": "Large language model for code generation",
                "abstract": "Transformer model for program synthesis.",
                "authors": ["Bob"],
                "keywords": ["LLM"],
                "year": 2025,
                "doi": "10.1/llm",
                "source": "Fake",
            },
            {
                "title": "Graph neural network for link prediction",
                "abstract": "Duplicate DOI should be skipped.",
                "authors": ["Alice"],
                "keywords": ["GNN"],
                "year": 2024,
                "doi": "https://doi.org/10.1/GNN",
                "source": "Fake",
            },
        ]


def test_pipeline_file_mode_writes_snapshot(tmp_path: Path) -> None:
    base = get_settings()
    data_dir = tmp_path / "data"
    settings = replace(
        base,
        root=tmp_path,
        data_dir=data_dir,
        papers_path=data_dir / "datasets" / "papers_dataset.json",
        paper_topics_path=data_dir / "processed" / "paper_topic.csv",
        topics_path=data_dir / "processed" / "topics.csv",
        evolution_path=data_dir / "evolution" / "topic_evolution.csv",
        glove_subset_path=data_dir / "processed" / "glove_subset.npz",
        llm_config_path=None,
        ingest_sources=("fake",),
        ingest_queries=("graph",),
        ingest_max_results=10,
        ingest_per_query_limit=10,
    )
    pipeline = IngestionPipeline(
        settings,
        sources_override={"fake": FakeSource()},
        sleep=lambda _seconds: None,
    )
    result = pipeline.run()
    assert result["fetched"] == 3
    assert result["inserted"] == 2
    assert result["skipped"] == 1
    payload = json.loads(
        (data_dir / "datasets" / "papers_dataset.json").read_text(encoding="utf-8")
    )
    assert len(payload["papers"]) == 2
    assert (data_dir / "processed" / "paper_topic.csv").is_file()
    assert (data_dir / "evolution" / "topic_evolution.csv").is_file()


def _mock_client(handler):
    transport = httpx.MockTransport(handler)
    client = httpx.Client(transport=transport)
    return RetryHttpClient(client=client, backoff_seconds=0)


def test_retry_client_does_not_sleep_past_deadline() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(429, headers={"Retry-After": "5"})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    http = RetryHttpClient(
        client=client,
        max_retries=3,
        backoff_seconds=1,
        deadline_monotonic=time.monotonic() + 0.2,
    )
    started = time.monotonic()
    with pytest.raises(httpx.HTTPStatusError):
        http.get("https://example.test/live")
    elapsed = time.monotonic() - started

    assert calls == ["https://example.test/live"]
    assert elapsed < 0.5


def test_semantic_scholar_429_hint_points_to_root_env(monkeypatch) -> None:
    monkeypatch.delenv("SEMANTIC_SCHOLAR_API_KEY", raising=False)
    monkeypatch.delenv("S2_API_KEY", raising=False)
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(429, headers={"Retry-After": "1"})
        )
    )
    http = RetryHttpClient(client=client, max_retries=1, backoff_seconds=0)

    with pytest.raises(RuntimeError, match="SEMANTIC_SCHOLAR_API_KEY.*project root .env"):
        SemanticScholarSource().fetch(
            http,
            "GraphRAG",
            5,
            from_year=2024,
            to_year=2026,
        )


def test_arxiv_source_parses_atom() -> None:
    atom = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <id>http://arxiv.org/abs/2501.00001v1</id>
    <published>2025-01-02T00:00:00Z</published>
    <title> A Graph Neural Network Paper </title>
    <summary> Link prediction with message passing. </summary>
    <author><name>Alice</name></author>
    <category term="cs.LG" />
  </entry>
</feed>"""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=atom, headers={"content-type": "application/atom+xml"})

    http = _mock_client(handler)
    items = ArxivSource().fetch(http, "graph neural network", 2)
    assert len(items) == 1
    assert items[0]["title"] == "A Graph Neural Network Paper"
    assert items[0]["year"] == 2025
    assert items[0]["authors"] == ["Alice"]
    assert items[0]["source"] == "arXiv"


def test_openalex_source_reconstructs_abstract() -> None:
    payload = {
        "results": [
            {
                "display_name": "Knowledge Graph Paper",
                "publication_year": 2024,
                "cited_by_count": 7,
                "doi": "https://doi.org/10.1/oa",
                "abstract_inverted_index": {"Graph": [0], "learning": [1]},
                "authorships": [
                    {
                        "author": {"display_name": "Alice"},
                        "raw_affiliation_strings": ["Demo University"],
                    }
                ],
                "keywords": [{"display_name": "Knowledge graph"}],
                "primary_location": {
                    "landing_page_url": "https://example.org/paper",
                    "source": {"display_name": "Demo Journal"},
                },
            }
        ]
    }

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    http = _mock_client(handler)
    items = OpenAlexSource().fetch(http, "knowledge graph", 5)
    assert len(items) == 1
    assert items[0]["abstract"] == "Graph learning"
    assert items[0]["doi"] == "10.1/oa"
    assert items[0]["authors"] == ["Alice"]
    assert items[0]["affiliation"] == "Demo University"


def test_corpus_filter_rejects_off_topic_and_non_cs_arxiv() -> None:
    assert not passes_corpus_filter(
        title="Clinical diagnosis of cancer",
        abstract="A hospital treatment study.",
        source="OpenAlex",
    )
    assert not passes_corpus_filter(
        title="Astrophysical observations",
        keywords=["astro-ph.CO"],
        source="arXiv",
    )
    assert passes_corpus_filter(
        title="Graph neural network for link prediction",
        abstract="Knowledge graph reasoning.",
        keywords=["cs.LG"],
        source="arXiv",
    )


def test_zenodo_and_figshare_sources_parse_metadata() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if "zenodo.org" in str(request.url):
            return httpx.Response(
                200,
                json={
                    "hits": {
                        "hits": [
                            {
                                "metadata": {
                                    "title": "Zenodo Graph Dataset",
                                    "description": "<p>Knowledge graph benchmark</p>",
                                    "creators": [{"name": "Alice"}],
                                    "keywords": ["GNN"],
                                    "publication_date": "2024-05-01",
                                    "doi": "10.5281/zenodo.1",
                                },
                                "links": {"html": "https://zenodo.org/records/1"},
                            }
                        ]
                    }
                },
            )
        return httpx.Response(
            200,
            json=[
                {
                    "title": "Figshare Code Benchmark",
                    "description": "<b>Program synthesis</b> dataset",
                    "authors": [{"full_name": "Bob"}],
                    "tags": ["code generation"],
                    "published_date": "2025-01-02",
                    "doi": "10.6084/m9.figshare.1",
                    "url": "https://figshare.com/articles/1",
                }
            ],
        )

    http = _mock_client(handler)
    zenodo = ZenodoSource().fetch(http, "graph dataset", 5)
    assert zenodo[0]["title"] == "Zenodo Graph Dataset"
    assert zenodo[0]["abstract"] == "Knowledge graph benchmark"
    assert zenodo[0]["doi"] == "10.5281/zenodo.1"
    figshare = FigshareSource().fetch(http, "code benchmark", 5)
    assert figshare[0]["authors"] == ["Bob"]
    assert figshare[0]["year"] == 2025
    assert figshare[0]["source"] == "Figshare"


def test_pubmed_source_parses_summary_and_abstract() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("esearch.fcgi"):
            return httpx.Response(200, json={"esearchresult": {"idlist": ["123"]}})
        if path.endswith("esummary.fcgi"):
            return httpx.Response(
                200,
                json={
                    "result": {
                        "123": {
                            "title": "Machine learning for clinical imaging",
                            "authors": [{"name": "Alice"}],
                            "pubdate": "2024 Jan",
                            "fulljournalname": "Demo Journal",
                            "articleids": [{"idtype": "doi", "value": "10.1/pubmed"}],
                        }
                    }
                },
            )
        return httpx.Response(
            200,
            text=(
                "<PubmedArticleSet><PubmedArticle><MedlineCitation>"
                "<PMID>123</PMID><Article><Abstract>"
                "<AbstractText>Deep learning imaging study.</AbstractText>"
                "</Abstract></Article></MedlineCitation></PubmedArticle></PubmedArticleSet>"
            ),
        )

    http = _mock_client(handler)
    items = PubMedSource().fetch(http, "machine learning imaging", 5)
    assert len(items) == 1
    assert items[0]["abstract"] == "Deep learning imaging study."
    assert items[0]["doi"] == "10.1/pubmed"
    assert items[0]["url"] == "https://pubmed.ncbi.nlm.nih.gov/123/"
