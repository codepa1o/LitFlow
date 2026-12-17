from __future__ import annotations

import asyncio

from app.config import get_settings
from app.dataset import LiteratureDataset, clean_text, split_authors
from app.survey import LlmConfig, generate_survey


def test_clean_text_removes_quote_pollution() -> None:
    assert clean_text('SimpliHuMoN: Simplifying Human Motion Prediction""') == (
        "SimpliHuMoN: Simplifying Human Motion Prediction"
    )
    assert clean_text('"Deep learning survey"') == "Deep learning survey"
    assert split_authors('Alice; Bob""') == ["Alice", "Bob"]


def test_dataset_and_retrieval_are_ready() -> None:
    dataset = LiteratureDataset(get_settings())
    assert len(dataset.papers) == 1225
    assert len(dataset.topics) == 8
    assert sum(1 for paper in dataset.papers if paper.title.endswith('"')) == 0
    semantic = dataset.semantic_search("graph neural network link prediction", 5)
    assert semantic["papers"]
    assert semantic["papers"][0]["similarity"] >= semantic["papers"][-1]["similarity"]
    keyword = dataset.keyword_search_local("GNN", 5)
    assert keyword["topics"]
    evolution = dataset.evolution_payload()
    assert evolution["years"]
    assert len(evolution["series"]) == 8
    graph = dataset.graph_explore(limit=24)
    assert graph["nodes"]
    assert graph["edges"]


def test_survey_dry_run_returns_evidence_without_llm() -> None:
    dataset = LiteratureDataset(get_settings())
    config = LlmConfig(
        api_key="",
        base_url="https://example.invalid",
        chat_url="",
        model="test-model",
        max_tokens=1024,
        temperature=0.2,
        timeout_seconds=5.0,
    )
    result = asyncio.run(
        generate_survey(
            dataset,
            config,
            topic="graph neural network",
            k=5,
        )
    )
    assert result["dryRun"] is True
    assert result["papers"]
    assert "graph neural network" in result["draftMarkdown"].lower()
    assert result["structured"]["references"]
