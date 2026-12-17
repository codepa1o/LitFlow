from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable

from ..dataset import LiteratureDataset, Paper


def _papers(source: LiteratureDataset | Iterable[Paper]) -> list[Paper]:
    if isinstance(source, LiteratureDataset):
        return list(source.papers)
    return list(source)


def build_collaboration_network(
    source: LiteratureDataset | Iterable[Paper],
) -> dict[str, Any]:
    node_paper_count: Counter[str] = Counter()
    edge_weights: Counter[tuple[str, str]] = Counter()
    edge_titles: dict[tuple[str, str], list[str]] = defaultdict(list)
    for paper in _papers(source):
        authors = list(dict.fromkeys(name for name in paper.authors_list if name))
        for author in authors:
            node_paper_count[author] += 1
        for left_index, left in enumerate(authors):
            for right in authors[left_index + 1 :]:
                first, second = sorted((left, right))
                if first == second:
                    continue
                key = (first, second)
                edge_weights[key] += 1
                if paper.title and paper.title not in edge_titles[key]:
                    edge_titles[key].append(paper.title)
    nodes = [
        {"id": author, "label": author, "paperCount": count}
        for author, count in sorted(node_paper_count.items())
    ]
    edges = [
        {
            "source": left,
            "target": right,
            "weight": weight,
            "samplePaperTitles": edge_titles[(left, right)][:5],
        }
        for (left, right), weight in sorted(edge_weights.items())
    ]
    return {
        "description": "作者共现关系网：同一篇论文中的作者两两连边，weight 为合作论文篇数",
        "nodeCount": len(nodes),
        "edgeCount": len(edges),
        "nodes": nodes,
        "edges": edges,
    }


def build_author_organizations(
    source: LiteratureDataset | Iterable[Paper],
) -> dict[str, Any]:
    records: list[dict[str, Any]] = []
    for paper in _papers(source):
        organization = paper.affiliation.strip()
        if not organization:
            continue
        for author in dict.fromkeys(name for name in paper.authors_list if name):
            record: dict[str, Any] = {
                "author": author,
                "organization": organization,
                "paperTitle": paper.title,
            }
            if paper.year is not None:
                record["year"] = paper.year
            records.append(record)
    return {
        "description": "作者—机构数据集：每条为一位作者在其论文上的机构元数据",
        "recordCount": len(records),
        "records": records,
    }


def write_author_exports(
    source: LiteratureDataset | Iterable[Paper],
    output_dir: Path,
) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    network = build_collaboration_network(source)
    organizations = build_author_organizations(source)

    network_path = output_dir / "author_collaboration_network.json"
    network_csv_path = output_dir / "author_collaboration_network.csv"
    organization_path = output_dir / "author_organization.json"
    organization_csv_path = output_dir / "author_organization.csv"

    network_path.write_text(
        json.dumps(network, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    with network_csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["source", "target", "weight", "samplePaperTitles"])
        for edge in network["edges"]:
            writer.writerow(
                [
                    edge["source"],
                    edge["target"],
                    edge["weight"],
                    " | ".join(edge.get("samplePaperTitles") or []),
                ]
            )

    organization_path.write_text(
        json.dumps(organizations, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    with organization_csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["author", "organization", "paperTitle", "year"])
        for record in organizations["records"]:
            writer.writerow(
                [
                    record["author"],
                    record["organization"],
                    record["paperTitle"],
                    record.get("year", ""),
                ]
            )

    return {
        "authors": network["nodeCount"],
        "collaborationEdges": network["edgeCount"],
        "organizationRecords": organizations["recordCount"],
        "files": [
            str(network_path),
            str(network_csv_path),
            str(organization_path),
            str(organization_csv_path),
        ],
    }
