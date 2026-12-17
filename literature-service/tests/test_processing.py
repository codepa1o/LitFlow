from __future__ import annotations

import csv
import json
from pathlib import Path

from app.config import get_settings
from app.dataset import LiteratureDataset, Paper
from app.processing.author_network import (
    build_collaboration_network,
    write_author_exports,
)
from app.processing.exports import export_all


def _paper(paper_id: str, title: str, authors: list[str], affiliation: str = "") -> Paper:
    return Paper(
        id=paper_id,
        title=title,
        abstract="Graph neural network and knowledge graph.",
        authors="; ".join(authors),
        authors_list=authors,
        citations=5,
        source="arXiv",
        url="https://arxiv.org/abs/1234.5678",
        year=2025,
        keywords="GNN, knowledge graph",
        keywords_list=["GNN", "knowledge graph"],
        venue="NeurIPS",
        affiliation=affiliation,
        subdomain="图神经网络与知识图谱",
        topic_id=4,
        topic_name="图神经网络与知识图谱",
        membership=0.9,
        index=0,
        doi="10.1000/test",
    )


def test_author_network_and_organization_exports(tmp_path: Path) -> None:
    papers = [
        _paper("p1", "Paper One", ["Alice", "Bob"], "Demo University"),
        _paper("p2", "Paper Two", ["Alice", "Bob", "Carol"], "Demo University"),
    ]
    network = build_collaboration_network(papers)
    assert network["nodeCount"] == 3
    assert network["edgeCount"] == 3
    ab_edge = next(
        edge
        for edge in network["edges"]
        if edge["source"] == "Alice" and edge["target"] == "Bob"
    )
    assert ab_edge["weight"] == 2
    assert len(ab_edge["samplePaperTitles"]) == 2

    result = write_author_exports(papers, tmp_path)
    assert result["organizationRecords"] == 5
    assert (tmp_path / "author_collaboration_network.json").is_file()
    assert (tmp_path / "author_collaboration_network.csv").is_file()
    assert (tmp_path / "author_organization.csv").is_file()


def test_export_all_writes_dataset_topic_graph_and_author_files(tmp_path: Path) -> None:
    dataset = LiteratureDataset(get_settings())
    result = export_all(dataset, tmp_path)
    expected = {
        "papers_dataset.csv",
        "papers_dataset.json",
        "topics.csv",
        "paper_topic.csv",
        "topic_summary.json",
        "topic_evolution.csv",
        "topic_evolution_wide.csv",
        "topic_kg_nodes.csv",
        "topic_kg_edges.csv",
        "author_collaboration_network.json",
        "author_collaboration_network.csv",
        "author_organization.json",
        "author_organization.csv",
    }
    assert expected.issubset({Path(path).name for path in result["files"]})
    assert result["papers"] == len(dataset.papers)
    with (tmp_path / "papers_dataset.csv").open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == len(dataset.papers)
    summary = json.loads((tmp_path / "topic_summary.json").read_text(encoding="utf-8"))
    assert len(summary) == 8
    node_rows = (tmp_path / "topic_kg_nodes.csv").read_text(encoding="utf-8-sig").splitlines()
    edge_rows = (tmp_path / "topic_kg_edges.csv").read_text(encoding="utf-8-sig").splitlines()
    assert len(node_rows) > len(dataset.papers)
    assert len(edge_rows) > len(dataset.papers)
