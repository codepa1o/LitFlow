from __future__ import annotations

import argparse
import json
import random
from collections import defaultdict
from pathlib import Path
from typing import Any


NO_ANSWER_QUERIES = (
    "medieval Portuguese pottery glaze composition",
    "baroque cathedral organ pipe metallurgy",
    "nineteenth century alpine railway timetable",
    "ancient Mesopotamian barley taxation tablets",
    "renaissance Venetian glassblowing guild rules",
    "eighteenth century Atlantic lighthouse lens design",
    "roman aqueduct maintenance inscriptions",
    "traditional Japanese indigo dye fermentation",
    "medieval Icelandic sheep wool trade routes",
    "byzantine mosaic gold leaf conservation methods",
)


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def build_cases(papers_path: Path, *, seed: int = 20261222) -> list[dict[str, Any]]:
    raw = json.loads(papers_path.read_text(encoding="utf-8-sig"))
    papers = raw.get("papers", raw) if isinstance(raw, dict) else raw
    usable: list[dict[str, Any]] = []
    for index, item in enumerate(papers, start=1):
        if not isinstance(item, dict):
            continue
        title = _clean(item.get("title"))
        abstract = _clean(item.get("abstract"))
        if len(title) < 12 or len(abstract) < 80:
            continue
        usable.append(
            {
                **item,
                "id": _clean(item.get("id")) or f"p-{index:04d}",
                "_topic": item.get("topicId") or item.get("subdomain") or "",
            }
        )
    random.Random(seed).shuffle(usable)
    if len(usable) < 40:
        raise ValueError("seed dataset needs at least 40 usable papers")

    cases: list[dict[str, Any]] = []
    used_titles: set[str] = set()
    for paper in usable:
        if len(cases) >= 30:
            break
        title = _clean(paper.get("title"))
        if title in used_titles:
            continue
        used_titles.add(title)
        abstract = _clean(paper.get("abstract"))
        cases.append(
            {
                "kind": "single_paper",
                "query": f"What does the paper '{title}' study?",
                "expected_paper_ids": [_clean(paper.get("id"))],
                "evidence_hint": abstract[:180],
            }
        )

    grouped: dict[tuple[Any, Any], list[dict[str, Any]]] = defaultdict(list)
    for paper in usable:
        key = (paper.get("_topic"), paper.get("year"))
        grouped[key].append(paper)
    multi_pairs: list[list[dict[str, Any]]] = []
    for group in grouped.values():
        if len(group) >= 2:
            multi_pairs.append(group[:2])
    random.Random(seed + 1).shuffle(multi_pairs)
    for pair in multi_pairs[:10]:
        keywords = []
        for paper in pair:
            for keyword in str(paper.get("keywords") or "").split(","):
                cleaned = _clean(keyword)
                if cleaned and cleaned not in keywords:
                    keywords.append(cleaned)
        query = "Compare research on " + ", ".join(keywords[:4])
        cases.append(
            {
                "kind": "multi_paper",
                "query": query,
                "expected_paper_ids": [_clean(item.get("id")) for item in pair],
            }
        )

    for query in NO_ANSWER_QUERIES:
        cases.append(
            {
                "kind": "no_answer",
                "query": query,
                "expected_paper_ids": [],
                "expect_no_answer": True,
            }
        )
    return cases[:50]


def main() -> int:
    parser = argparse.ArgumentParser(description="Build LitFlow RAG retrieval evaluation cases")
    parser.add_argument(
        "--input",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "data" / "datasets" / "papers_dataset.json",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "data" / "eval" / "rag_eval_cases.jsonl",
    )
    args = parser.parse_args()
    cases = build_cases(args.input)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        "\n".join(json.dumps(item, ensure_ascii=False) for item in cases) + "\n",
        encoding="utf-8",
    )
    print(f"wrote {len(cases)} cases to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
