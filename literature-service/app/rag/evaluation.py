from __future__ import annotations

import json
from pathlib import Path
from statistics import mean
from typing import Any

from .config import RagConfig
from .repository import RagRepository
from .retriever import RagRetriever


def load_eval_cases(path: Path) -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    for line_number, raw_line in enumerate(
        path.read_text(encoding="utf-8-sig").splitlines(),
        start=1,
    ):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid JSON on line {line_number}: {exc}") from exc
        if not isinstance(payload, dict) or not str(payload.get("query") or "").strip():
            raise ValueError(f"line {line_number} must contain a non-empty query")
        cases.append(payload)
    if not cases:
        raise ValueError("evaluation dataset contains no cases")
    return cases


def evaluate_retrieval(
    retriever: RagRetriever,
    cases: list[dict[str, Any]],
    *,
    default_paper_ids: list[str] | None = None,
    limit: int = 6,
    rerank: bool | None = None,
    scope: str = "personal",
    viewer_user_id: str | None = None,
) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    failed_cases = 0
    for case in cases:
        query = str(case.get("query") or "").strip()
        expected_papers = [
            str(item)
            for item in (case.get("expected_paper_ids") or [])
            if str(item).strip()
        ]
        expected_pages = [
            item for item in (case.get("expected_pages") or []) if isinstance(item, dict)
        ]
        paper_ids = [
            str(item)
            for item in (case.get("paper_ids") or default_paper_ids or [])
            if str(item).strip()
        ]
        retrieval = retriever.retrieve(
            query,
            paper_ids,
            limit=limit,
            rerank=rerank,
            scope=scope,
            viewer_user_id=viewer_user_id,
        )
        evidence = list(retrieval.get("evidence") or [])
        retrieved_papers = [str(item.get("paperId") or "") for item in evidence]
        first_rank = 0
        for rank, paper_id in enumerate(retrieved_papers, start=1):
            if paper_id in expected_papers:
                first_rank = rank
                break
        recall = (
            len(set(retrieved_papers) & set(expected_papers)) / len(set(expected_papers))
            if expected_papers
            else 1.0
        )
        mrr = 1.0 / first_rank if first_rank else 0.0
        page_hits = 0
        for expected in expected_pages:
            paper_id = str(expected.get("paperId") or expected.get("paper_id") or "")
            page = expected.get("page", expected.get("pageStart"))
            if not isinstance(page, int) or not paper_id:
                continue
            for item in evidence:
                if str(item.get("paperId") or "") != paper_id:
                    continue
                page_start = item.get("pageStart")
                page_end = item.get("pageEnd") or page_start
                if (
                    isinstance(page_start, int)
                    and isinstance(page_end, int)
                    and page_start <= page <= page_end
                ):
                    page_hits += 1
                    break
        page_accuracy = page_hits / len(expected_pages) if expected_pages else None
        if retrieval.get("degraded") and not evidence:
            failed_cases += 1
        rows.append(
            {
                "query": query,
                "expectedPaperIds": expected_papers,
                "retrievedPaperIds": retrieved_papers,
                "recallAtK": round(recall, 6),
                "mrr": round(mrr, 6),
                "pageCitationAccuracy": (
                    round(page_accuracy, 6) if page_accuracy is not None else None
                ),
                "evidenceCount": len(evidence),
                "latencyMs": retrieval.get("latencyMs"),
                "degraded": retrieval.get("degraded"),
                "degradedReasons": retrieval.get("degradedReasons") or [],
            }
        )
    page_scores = [row["pageCitationAccuracy"] for row in rows if row["pageCitationAccuracy"] is not None]
    return {
        "cases": len(rows),
        "limit": limit,
        "failedCases": failed_cases,
        "recallAtK": round(mean(row["recallAtK"] for row in rows), 6),
        "mrr": round(mean(row["mrr"] for row in rows), 6),
        "pageCitationAccuracy": (
            round(mean(page_scores), 6) if page_scores else None
        ),
        "meanLatencyMs": round(
            mean(float(row["latencyMs"] or 0) for row in rows),
            2,
        ),
        "details": rows,
    }


def evaluate_file(
    config: RagConfig,
    repository: RagRepository,
    dataset_path: Path,
    *,
    limit: int = 6,
    rerank: bool | None = None,
    scope: str = "personal",
    viewer_user_id: str | None = None,
) -> dict[str, Any]:
    retriever = RagRetriever(config, repository)
    cases = load_eval_cases(dataset_path)
    return evaluate_retrieval(
        retriever,
        cases,
        default_paper_ids=repository.all_known_paper_ids(),
        limit=limit,
        rerank=rerank,
        scope=scope,
        viewer_user_id=viewer_user_id,
    )
