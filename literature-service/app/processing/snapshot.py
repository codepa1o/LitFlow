from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from ..config import Settings
from ..dataset import LiteratureDataset, TOPIC_SPECS, normalize_key
from ..ingestion.models import export_paper_dict


def write_dataset_files(settings: Settings, dataset: LiteratureDataset) -> None:
    data_dir = settings.data_dir
    datasets_dir = data_dir / "datasets"
    processed_dir = data_dir / "processed"
    evolution_dir = data_dir / "evolution"
    for directory in (datasets_dir, processed_dir, evolution_dir):
        directory.mkdir(parents=True, exist_ok=True)

    papers_payload = {
        "papers": [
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
            }
            for paper in dataset.papers
        ]
    }
    (datasets_dir / "papers_dataset.json").write_text(
        json.dumps(papers_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    with (processed_dir / "paper_topic.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "paper_title",
                "topic_id",
                "topic_name",
                "probability",
                "title",
                "keywords",
                "language",
            ]
        )
        for paper in dataset.papers:
            writer.writerow(
                [
                    paper.title,
                    paper.topic_id,
                    paper.topic_name,
                    f"{paper.membership:.4f}",
                    paper.title,
                    paper.keywords,
                    "en",
                ]
            )

    with (processed_dir / "topics.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "topic_id",
                "topic_title",
                "topic_name",
                "representative_phrase",
                "keywords",
                "avg_year",
                "paper_count",
                "representative_papers",
                "paper_titles",
                "summary",
            ]
        )
        for topic in dataset.topics.values():
            representatives = [
                paper.title
                for paper in sorted(
                    (item for item in dataset.papers if item.topic_id == topic.id),
                    key=lambda item: (-item.citations, -(item.year or 0)),
                )[:5]
            ]
            writer.writerow(
                [
                    topic.id,
                    topic.title,
                    topic.name,
                    ", ".join(topic.keywords[:3]),
                    "; ".join(topic.keywords),
                    f"{topic.avg_year:.2f}",
                    topic.paper_count,
                    "; ".join(representatives),
                    "；".join(representatives),
                    f"{topic.name}：{topic.paper_count} 篇论文",
                ]
            )

    years = [int(year) for year in dataset.evolution.get("years", [])]
    series_by_topic = {
        int(series["topicId"]): [float(value) for value in series.get("values", [])]
        for series in dataset.evolution.get("series", [])
    }
    with (evolution_dir / "topic_evolution.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as handle:
        writer = csv.writer(handle)
        topic_ids = [topic_id for topic_id, _, _ in TOPIC_SPECS]
        writer.writerow(["year"] + [f"topic_{topic_id}" for topic_id in topic_ids])
        for index, year in enumerate(years):
            writer.writerow(
                [year]
                + [
                    f"{series_by_topic.get(topic_id, [])[index]:.6f}"
                    if index < len(series_by_topic.get(topic_id, []))
                    else ""
                    for topic_id in topic_ids
                ]
            )

    statistics = {
        "papers": len(dataset.papers),
        "topics": len(dataset.topics),
        "missingAbstracts": dataset.missing_abstracts,
        "semanticEngine": dataset.semantic.engine,
        "topicCounts": {
            str(topic.id): topic.paper_count for topic in dataset.topics.values()
        },
    }
    (processed_dir / "statistics.json").write_text(
        json.dumps(statistics, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def merge_records_with_existing(
    settings: Settings,
    records: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    existing: list[dict[str, Any]] = []
    papers_path = settings.data_dir / "datasets" / "papers_dataset.json"
    if papers_path.is_file():
        payload = json.loads(papers_path.read_text(encoding="utf-8-sig"))
        raw_items = payload.get("papers", []) if isinstance(payload, dict) else payload
        if isinstance(raw_items, list):
            existing = [item for item in raw_items if isinstance(item, dict)]
    merged: dict[str, dict[str, Any]] = {}
    for item in existing:
        title = str(item.get("title") or "").strip()
        year = item.get("year")
        key = f"title:{normalize_key(title)}:{year or ''}"
        merged[key] = item
    for record in records:
        dedup_key = str(record.get("dedup_key") or "")
        if not dedup_key:
            continue
        merged[dedup_key] = {
            **export_paper_dict(record),
            "id": record.get("id", ""),
            "topicId": record.get("topic_id"),
            "membership": record.get("membership"),
        }
    return list(merged.values())
