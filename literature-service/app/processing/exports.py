from __future__ import annotations

import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from ..dataset import LiteratureDataset, TOPIC_SPECS
from ..ingestion.models import export_paper_dict
from .author_network import write_author_exports


def _paper_record(paper) -> dict[str, Any]:
    return {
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
            }
        ),
        "doi": paper.doi,
        "id": paper.id,
        "topicId": paper.topic_id,
        "topicName": paper.topic_name,
        "membership": paper.membership,
    }


def _write_papers_csv(dataset: LiteratureDataset, path: Path) -> None:
    headers = [
        "id",
        "title",
        "abstract",
        "authors",
        "citations",
        "source",
        "url",
        "year",
        "affiliation",
        "keywords",
        "author_relation_notes",
        "subdomain",
        "venue",
        "doi",
        "topic_id",
        "topic_name",
        "membership",
    ]
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(headers)
        for paper in dataset.papers:
            writer.writerow(
                [
                    paper.id,
                    paper.title,
                    paper.abstract,
                    paper.authors,
                    paper.citations,
                    paper.source,
                    paper.url,
                    paper.year or "",
                    paper.affiliation,
                    paper.keywords,
                    paper.author_relation_notes,
                    paper.subdomain or paper.topic_name,
                    paper.venue,
                    paper.doi,
                    paper.topic_id,
                    paper.topic_name,
                    f"{paper.membership:.4f}",
                ]
            )


def _write_papers_json(dataset: LiteratureDataset, path: Path) -> None:
    payload = {
        "papers": [_paper_record(paper) for paper in dataset.papers],
    }
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _topic_summary(dataset: LiteratureDataset) -> list[dict[str, Any]]:
    summary: list[dict[str, Any]] = []
    for topic in sorted(dataset.topics.values(), key=lambda item: item.id):
        representatives = sorted(
            (paper for paper in dataset.papers if paper.topic_id == topic.id),
            key=lambda paper: (-paper.citations, -(paper.year or 0), paper.title),
        )[:5]
        summary.append(
            {
                **topic.to_dict(),
                "representativePapers": [
                    {
                        "id": paper.id,
                        "title": paper.title,
                        "year": paper.year,
                        "citations": paper.citations,
                        "url": paper.url,
                    }
                    for paper in representatives
                ],
            }
        )
    return summary


def _write_topics(dataset: LiteratureDataset, output_dir: Path) -> list[str]:
    topics_path = output_dir / "topics.csv"
    paper_topics_path = output_dir / "paper_topic.csv"
    with topics_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "topic_id",
                "topic_name",
                "color",
                "keywords",
                "avg_year",
                "paper_count",
                "total_citations",
                "hotness",
                "influence",
            ]
        )
        for topic in sorted(dataset.topics.values(), key=lambda item: item.id):
            writer.writerow(
                [
                    topic.id,
                    topic.name,
                    topic.color,
                    "; ".join(topic.keywords),
                    f"{topic.avg_year:.2f}",
                    topic.paper_count,
                    topic.total_citations,
                    f"{topic.hotness:.2f}",
                    f"{topic.influence:.2f}",
                ]
            )
    with paper_topics_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["paper_id", "paper_title", "topic_id", "topic_name", "probability"])
        for paper in dataset.papers:
            writer.writerow(
                [
                    paper.id,
                    paper.title,
                    paper.topic_id,
                    paper.topic_name,
                    f"{paper.membership:.4f}",
                ]
            )
    return [str(topics_path), str(paper_topics_path)]


def _write_evolution(dataset: LiteratureDataset, output_dir: Path) -> list[str]:
    evolution = dataset.evolution_payload()
    years = [int(year) for year in evolution["years"]]
    long_path = output_dir / "topic_evolution.csv"
    wide_path = output_dir / "topic_evolution_wide.csv"
    series_by_topic = {
        int(item["topicId"]): item for item in evolution.get("series", [])
    }
    with long_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["year", "topic_id", "topic_name", "value"])
        for year_index, year in enumerate(years):
            for topic_id, _, _ in TOPIC_SPECS:
                series = series_by_topic.get(topic_id, {})
                values = series.get("values", [])
                if year_index < len(values):
                    writer.writerow(
                        [
                            year,
                            topic_id,
                            series.get("name", f"主题 {topic_id}"),
                            f"{float(values[year_index]):.6f}",
                        ]
                    )
    with wide_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["year"] + [f"topic_{topic_id}" for topic_id, _, _ in TOPIC_SPECS])
        for year_index, year in enumerate(years):
            row: list[Any] = [year]
            for topic_id, _, _ in TOPIC_SPECS:
                values = series_by_topic.get(topic_id, {}).get("values", [])
                row.append(
                    f"{float(values[year_index]):.6f}"
                    if year_index < len(values)
                    else ""
                )
            writer.writerow(row)
    return [str(long_path), str(wide_path)]


def _short_hash(value: str) -> str:
    return hashlib.sha1(value.encode("utf-8")).hexdigest()[:12]


def _build_topic_kg(
    dataset: LiteratureDataset,
) -> tuple[list[list[str]], list[list[str]]]:
    node_rows: list[list[str]] = [["id", "type", "name", "extra"]]
    edge_rows: list[list[str]] = [["source", "target", "relation", "extra"]]
    topic_ids = {topic.id: f"T{topic.id}" for topic in dataset.topics.values()}
    node_seen: set[str] = set()
    for topic in sorted(dataset.topics.values(), key=lambda item: item.id):
        node_seen.add(topic_ids[topic.id])
        node_rows.append(
            [
                topic_ids[topic.id],
                "Topic",
                topic.name,
                json.dumps(
                    {
                        "paperCount": topic.paper_count,
                        "hotness": topic.hotness,
                        "color": topic.color,
                    },
                    ensure_ascii=False,
                ),
            ]
        )

    keyword_ids: dict[str, str] = {}
    author_ids: dict[str, str] = {}
    year_ids: dict[int, str] = {}
    topic_keywords: dict[int, set[str]] = defaultdict(set)
    edge_seen: set[tuple[str, str, str]] = set()
    for paper in dataset.papers:
        paper_node = f"P{paper.id}"
        node_seen.add(paper_node)
        node_rows.append(
            [
                paper_node,
                "Paper",
                paper.title,
                json.dumps(
                    {
                        "year": paper.year,
                        "doi": paper.doi,
                        "url": paper.url,
                        "citations": paper.citations,
                    },
                    ensure_ascii=False,
                ),
            ]
        )
        if paper.year is not None:
            year_node = year_ids.setdefault(paper.year, f"Y{paper.year}")
            if year_node not in node_seen:
                node_seen.add(year_node)
                node_rows.append([year_node, "Year", str(paper.year), ""])
            key = (paper_node, year_node, "paper_in_year")
            if key not in edge_seen:
                edge_seen.add(key)
                edge_rows.append([paper_node, year_node, "paper_in_year", ""])
        if paper.topic_id in topic_ids:
            key = (topic_ids[paper.topic_id], paper_node, "topic_has_paper")
            if key not in edge_seen:
                edge_seen.add(key)
                edge_rows.append([topic_ids[paper.topic_id], paper_node, "topic_has_paper", ""])
        for author in dict.fromkeys(name for name in paper.authors_list if name):
            author_node = author_ids.setdefault(author, f"A{_short_hash(author)}")
            if author_node not in node_seen:
                node_seen.add(author_node)
                node_rows.append([author_node, "Author", author, ""])
            key = (paper_node, author_node, "paper_authored_by")
            if key not in edge_seen:
                edge_seen.add(key)
                edge_rows.append([paper_node, author_node, "paper_authored_by", ""])
        if paper.topic_id not in topic_ids:
            continue
        for keyword in paper.keywords_list:
            cleaned = keyword.strip()
            if len(cleaned) < 2 or cleaned.lower() in {"no keywords", "unknown"}:
                continue
            keyword_node = keyword_ids.setdefault(cleaned, f"K{_short_hash(cleaned.lower())}")
            if keyword_node not in node_seen:
                node_seen.add(keyword_node)
                node_rows.append([keyword_node, "Keyword", cleaned, ""])
            topic_keywords[paper.topic_id].add(keyword_node)
            key = (topic_ids[paper.topic_id], keyword_node, "topic_has_keyword")
            if key not in edge_seen:
                edge_seen.add(key)
                edge_rows.append([topic_ids[paper.topic_id], keyword_node, "topic_has_keyword", ""])

    topic_ids_sorted = sorted(topic_ids)
    for left_index, left in enumerate(topic_ids_sorted):
        for right in topic_ids_sorted[left_index + 1 :]:
            left_keywords = topic_keywords.get(left, set())
            right_keywords = topic_keywords.get(right, set())
            shared = left_keywords & right_keywords
            union = left_keywords | right_keywords
            if len(shared) < 5 or not union:
                continue
            jaccard = len(shared) / len(union)
            if jaccard >= 0.15:
                edge_rows.append(
                    [
                        topic_ids[left],
                        topic_ids[right],
                        "topic_related_to",
                        f"jaccard={jaccard:.3f}",
                    ]
                )
    return node_rows, edge_rows


def _write_topic_kg(dataset: LiteratureDataset, output_dir: Path) -> list[str]:
    nodes_path = output_dir / "topic_kg_nodes.csv"
    edges_path = output_dir / "topic_kg_edges.csv"
    node_rows, edge_rows = _build_topic_kg(dataset)
    with nodes_path.open("w", encoding="utf-8-sig", newline="") as handle:
        csv.writer(handle).writerows(node_rows)
    with edges_path.open("w", encoding="utf-8-sig", newline="") as handle:
        csv.writer(handle).writerows(edge_rows)
    return [str(nodes_path), str(edges_path)]


def export_all(dataset: LiteratureDataset, output_dir: Path) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    papers_csv = output_dir / "papers_dataset.csv"
    papers_json = output_dir / "papers_dataset.json"
    topic_summary_path = output_dir / "topic_summary.json"
    _write_papers_csv(dataset, papers_csv)
    _write_papers_json(dataset, papers_json)
    topic_summary_path.write_text(
        json.dumps(_topic_summary(dataset), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    files = [str(papers_csv), str(papers_json), str(topic_summary_path)]
    files.extend(_write_topics(dataset, output_dir))
    files.extend(_write_evolution(dataset, output_dir))
    files.extend(_write_topic_kg(dataset, output_dir))
    authors = write_author_exports(dataset, output_dir)
    files.extend(authors.pop("files"))
    return {
        "papers": len(dataset.papers),
        "topics": len(dataset.topics),
        "files": files,
        "authorNetwork": authors,
    }
