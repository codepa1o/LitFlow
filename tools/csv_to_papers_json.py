#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
将主 CSV（12 列 refetched 格式）转为 Java 流水线使用的 JSON 数据集目录：

- data/datasets/papers_dataset.json
- data/datasets/author_collaboration_network.json（与 AuthorDatasetsExporter 结构一致）
- data/datasets/author_organization.json
- data/datasets/author_collaboration_network.csv（边表：source, target, weight, samplePaperTitles）
- data/datasets/author_organization.csv（作者—机构：author, organization, paperTitle, year）

用法（在项目根目录）:
  python tools/csv_to_papers_json.py [输入.csv] [输出目录]

默认输出目录: data/datasets
"""

from __future__ import annotations

import csv
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT = ROOT / "ai_hardware_papers_dataset_refetched_test.csv"
DEFAULT_OUT_DIR = ROOT / "data" / "datasets"
AUTHOR_SPLIT = re.compile(r"\s*[;,]\s*")
EDGE_QUOTES = frozenset({'"', "'", "\u201c", "\u201d"})


def strip_edge_quotes(s: str) -> str:
    t = s.strip()
    changed = True
    while changed and t:
        changed = False
        if t[0] in EDGE_QUOTES:
            t = t[1:].strip()
            changed = True
        if t and t[-1] in EDGE_QUOTES:
            t = t[:-1].strip()
            changed = True
    return t


def parse_authors(authors_str: str | None) -> list[str]:
    if not authors_str or not str(authors_str).strip():
        return []
    names: list[str] = []
    for part in AUTHOR_SPLIT.split(str(authors_str).strip()):
        n = strip_edge_quotes(part)
        if n:
            names.append(n)
    return names


def build_collaboration_network(papers: list[dict]) -> dict:
    node_paper_count: dict[str, int] = defaultdict(int)
    edge_weight: dict[tuple[str, str], int] = defaultdict(int)
    edge_titles: dict[tuple[str, str], list[str]] = defaultdict(list)

    for p in papers:
        authors = parse_authors(p.get("authors"))
        title = (p.get("title") or "").strip()
        for a in authors:
            node_paper_count[a] += 1
        for i in range(len(authors)):
            for j in range(i + 1, len(authors)):
                x, y = authors[i], authors[j]
                left, right = (x, y) if x <= y else (y, x)
                key = (left, right)
                edge_weight[key] += 1
                if title and len(edge_titles[key]) < 5 and title not in edge_titles[key]:
                    edge_titles[key].append(title)

    sorted_authors = sorted(node_paper_count.keys())
    nodes = [
        {"id": name, "label": name, "paperCount": node_paper_count[name]}
        for name in sorted_authors
    ]
    edges = []
    for (left, right), w in sorted(edge_weight.items(), key=lambda x: (x[0][0], x[0][1])):
        e: dict = {"source": left, "target": right, "weight": w}
        ts = edge_titles.get((left, right))
        if ts:
            e["samplePaperTitles"] = ts
        edges.append(e)

    return {
        "description": "作者共现关系网：同一篇论文中的作者两两连边，weight 为合作论文篇数",
        "nodeCount": len(nodes),
        "edgeCount": len(edges),
        "nodes": nodes,
        "edges": edges,
    }


def build_author_organization(papers: list[dict]) -> dict:
    records: list[dict] = []
    for p in papers:
        org = (p.get("affiliationText") or "").strip()
        if not org:
            continue
        authors = parse_authors(p.get("authors"))
        title = (p.get("title") or "").strip()
        year = p.get("year")
        for author in authors:
            row: dict = {"author": author, "organization": org, "paperTitle": title}
            if year is not None:
                row["year"] = year
            records.append(row)

    return {
        "description": "作者—机构数据集：每条为一位作者在其论文上的机构元数据（机构字段为论文级时多作者共享同一条说明）",
        "recordCount": len(records),
        "records": records,
    }

# CSV 表头 -> JSON 字段（与 PaperDatasetLoader 一致）
COL_MAP = {
    "摘要": "abstract",
    "作者": "authors",
    "引用数": "citations",
    "来源": "source",
    "标题": "title",
    "URL": "url",
    "年份": "year",
    "作者组织机构": "affiliationText",
    "关键词": "keywords",
    "作者关系网": "authorRelationNotes",
    "期刊/会议": "venue",
    "细分领域(8大主题)": "subdomain",
}


def row_to_paper(row: dict) -> dict:
    out: dict = {}
    for zh, en in COL_MAP.items():
        if zh not in row:
            continue
        v = row[zh]
        if v is None:
            continue
        if isinstance(v, str):
            v = v.strip()
        if v == "":
            continue
        if en == "citations":
            try:
                out["citations"] = int(str(v).replace(",", "").strip())
            except ValueError:
                out["citations"] = 0
            continue
        if en == "year":
            try:
                out["year"] = int(str(v).strip())
            except ValueError:
                pass
            continue
        out[en] = v
    return out


def write_collaboration_network_csv(path: Path, net: dict) -> None:
    """边表 CSV，便于 Excel / Gephi 等打开。"""
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["source", "target", "weight", "samplePaperTitles"])
        for e in net.get("edges", []):
            titles = e.get("samplePaperTitles") or []
            joined = " | ".join(str(t) for t in titles) if titles else ""
            w.writerow([e.get("source", ""), e.get("target", ""), e.get("weight", 0), joined])


def write_author_organization_csv(path: Path, org: dict) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["author", "organization", "paperTitle", "year"])
        for r in org.get("records", []):
            w.writerow(
                [
                    r.get("author", ""),
                    r.get("organization", ""),
                    r.get("paperTitle", ""),
                    r.get("year", ""),
                ]
            )


def main() -> None:
    in_path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_INPUT
    out_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else DEFAULT_OUT_DIR

    if not in_path.is_file():
        print("找不到输入 CSV:", in_path)
        sys.exit(1)

    out_dir.mkdir(parents=True, exist_ok=True)
    papers_path = out_dir / "papers_dataset.json"
    network_path = out_dir / "author_collaboration_network.json"
    org_path = out_dir / "author_organization.json"
    network_csv_path = out_dir / "author_collaboration_network.csv"
    org_csv_path = out_dir / "author_organization.csv"

    papers: list[dict] = []
    with in_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            p = row_to_paper(row)
            if p.get("title") or p.get("abstract"):
                papers.append(p)

    net_doc = build_collaboration_network(papers)
    org_doc = build_author_organization(papers)

    papers_path.write_text(
        json.dumps({"papers": papers}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    network_path.write_text(
        json.dumps(net_doc, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    org_path.write_text(
        json.dumps(org_doc, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    write_collaboration_network_csv(network_csv_path, net_doc)
    write_author_organization_csv(org_csv_path, org_doc)
    print("写入:", papers_path, "论文条数:", len(papers))
    print("写入:", network_path)
    print("写入:", org_path)
    print("写入:", network_csv_path)
    print("写入:", org_csv_path)


if __name__ == "__main__":
    main()
