from __future__ import annotations

import math
import re
import time
from collections import Counter
from typing import Any

from .config import RagConfig
from .embedding import EmbeddingClient, RerankClient
from .repository import RagRepository


def _sigmoid(value: float) -> float:
    if value >= 0:
        z = math.exp(-min(value, 60.0))
        return 1.0 / (1.0 + z)
    z = math.exp(max(value, -60.0))
    return z / (1.0 + z)


def _display_score(score: float) -> float:
    if 0.0 <= score <= 1.0:
        return score
    return _sigmoid(score)


class RagRetriever:
    def __init__(
        self,
        config: RagConfig,
        repository: RagRepository,
        *,
        embedder: EmbeddingClient | None = None,
        reranker: RerankClient | None = None,
    ) -> None:
        self.config = config
        self.repository = repository
        self.embedder = embedder or EmbeddingClient(config)
        self.reranker = reranker or RerankClient(config)

    def retrieve(
        self,
        query: str,
        paper_ids: list[str],
        *,
        limit: int | None = None,
        rerank: bool | None = None,
        scope: str = "personal",
        viewer_user_id: str | None = None,
        year_from: int | None = None,
        year_to: int | None = None,
    ) -> dict[str, Any]:
        started = time.monotonic()
        cleaned = re.sub(r"\s+", " ", str(query or "")).strip()[:1000]
        allowed_ids = list(dict.fromkeys(str(item) for item in paper_ids if str(item).strip()))
        top_n = max(1, min(int(limit or self.config.top_n), 20))
        degraded_reasons: list[str] = []
        if not cleaned:
            return {
                "query": "",
                "evidence": [],
                "engine": "none",
                "embeddingModel": self.embedder.model,
                "rerankModel": self.reranker.model if rerank else "",
                "degraded": True,
                "degradedReasons": ["empty_query"],
                "latencyMs": 0,
            }
        if not allowed_ids:
            return {
                "query": cleaned,
                "evidence": [],
                "engine": "none",
                "embeddingModel": self.embedder.model,
                "rerankModel": self.reranker.model if rerank else "",
                "degraded": True,
                "degradedReasons": ["no_accessible_papers"],
                "latencyMs": int((time.monotonic() - started) * 1000),
            }
        if not self.repository.available:
            return {
                "query": cleaned,
                "evidence": [],
                "engine": "unavailable",
                "embeddingModel": self.embedder.model,
                "rerankModel": "",
                "degraded": True,
                "degradedReasons": [self.repository.last_error or "rag_storage_unavailable"],
                "latencyMs": int((time.monotonic() - started) * 1000),
            }

        candidate_k = min(100, max(self.config.top_k, top_n * 4, 20))
        vector_rows: list[dict[str, Any]] = []
        try:
            query_vector = self.embedder.embed_query(cleaned)
            vector_rows = self.repository.vector_search(
                query_vector,
                allowed_ids,
                limit=candidate_k,
                scope=scope,
                viewer_user_id=viewer_user_id,
            )
        except Exception as exc:
            degraded_reasons.append(f"vector_retrieval_failed: {exc}")

        lexical_rows: list[dict[str, Any]] = []
        try:
            lexical_rows = self.repository.lexical_search(
                cleaned,
                allowed_ids,
                limit=candidate_k,
                scope=scope,
                viewer_user_id=viewer_user_id,
            )
        except Exception as exc:
            degraded_reasons.append(f"lexical_retrieval_failed: {exc}")

        fused: dict[str, dict[str, Any]] = {}
        rrf_constant = 60.0
        for rank, row in enumerate(vector_rows, start=1):
            chunk_id = str(row.get("chunkId") or "")
            if not chunk_id:
                continue
            current = fused.setdefault(chunk_id, {**row, "fusionScore": 0.0})
            current["fusionScore"] += 1.0 / (rrf_constant + rank)
            current["vectorRank"] = rank
        for rank, row in enumerate(lexical_rows, start=1):
            chunk_id = str(row.get("chunkId") or "")
            if not chunk_id:
                continue
            if chunk_id in fused:
                current = fused[chunk_id]
                current["lexicalScore"] = max(
                    float(current.get("lexicalScore") or 0.0),
                    float(row.get("lexicalScore") or 0.0),
                )
                current["vectorScore"] = max(
                    float(current.get("vectorScore") or 0.0),
                    float(row.get("vectorScore") or 0.0),
                )
            else:
                current = fused[chunk_id] = {**row, "fusionScore": 0.0}
            current["fusionScore"] += 1.0 / (rrf_constant + rank)
            current["lexicalRank"] = rank

        candidates = list(fused.values())
        for item in candidates:
            vector_score = max(0.0, min(1.0, float(item.get("vectorScore") or 0.0)))
            lexical_score = max(0.0, min(1.0, float(item.get("lexicalScore") or 0.0)))
            if vector_score > 0 and lexical_score > 0:
                item["hybridScore"] = 0.7 * vector_score + 0.3 * lexical_score
            elif vector_score > 0:
                item["hybridScore"] = vector_score
            else:
                item["hybridScore"] = lexical_score
            item["fusionScore"] = float(item.get("fusionScore") or 0.0)

        if year_from is not None or year_to is not None:
            filtered: list[dict[str, Any]] = []
            for item in candidates:
                year = item.get("year")
                if not isinstance(year, int):
                    continue
                if year_from is not None and year < year_from:
                    continue
                if year_to is not None and year > year_to:
                    continue
                filtered.append(item)
            candidates = filtered

        candidates.sort(
            key=lambda item: (
                -float(item.get("fusionScore") or 0.0),
                -float(item.get("hybridScore") or 0.0),
                -int(item.get("citations") or 0),
                int(item.get("chunkIndex") or 0),
            )
        )
        used_rerank = False
        should_rerank = self.reranker.enabled if rerank is None else bool(rerank)
        if candidates and should_rerank and self.reranker.enabled:
            rerank_inputs = candidates[: min(len(candidates), max(candidate_k, top_n * 3))]
            rerank_texts = [
                "\n".join(
                    part
                    for part in (
                        str(item.get("title") or ""),
                        str(item.get("section") or ""),
                        str(item.get("quote") or "")[:4000],
                    )
                    if part
                )
                for item in rerank_inputs
            ]
            try:
                scores = self.reranker.rerank(cleaned, rerank_texts)
                if scores is not None:
                    used_rerank = True
                    for item, score in zip(rerank_inputs, scores, strict=True):
                        item["rerankScore"] = float(score)
                    rerank_inputs.sort(
                        key=lambda item: (
                            -float(item.get("rerankScore") or 0.0),
                            -float(item.get("fusionScore") or 0.0),
                        )
                    )
                    reranked_ids = {id(item) for item in rerank_inputs}
                    candidates = rerank_inputs + [
                        item for item in candidates if id(item) not in reranked_ids
                    ]
            except Exception as exc:
                degraded_reasons.append(f"rerank_failed: {exc}")

        deduped: list[dict[str, Any]] = []
        seen: set[tuple[str, str]] = set()
        for item in candidates:
            key = (
                str(item.get("paperId") or ""),
                str(item.get("contentHash") or item.get("chunkId") or ""),
            )
            if key in seen:
                continue
            seen.add(key)
            deduped.append(item)

        max_per_paper = top_n if len(allowed_ids) == 1 else 3
        per_paper: Counter[str] = Counter()
        selected: list[dict[str, Any]] = []
        overflow: list[dict[str, Any]] = []
        for item in deduped:
            paper_id = str(item.get("paperId") or "")
            if per_paper[paper_id] < max_per_paper:
                selected.append(item)
                per_paper[paper_id] += 1
            else:
                overflow.append(item)
            if len(selected) >= top_n:
                break
        if len(selected) < top_n:
            for item in overflow:
                selected.append(item)
                if len(selected) >= top_n:
                    break

        evidence: list[dict[str, Any]] = []
        for index, item in enumerate(selected[:top_n], start=1):
            rerank_score = item.get("rerankScore")
            if rerank_score is not None:
                raw_score = _display_score(float(rerank_score))
            else:
                raw_score = float(item.get("hybridScore") or 0.0)
            evidence.append(
                {
                    "refId": f"E{index}",
                    "chunkId": item.get("chunkId"),
                    "paperId": item.get("paperId"),
                    "chunkIndex": item.get("chunkIndex"),
                    "title": item.get("title") or "",
                    "authors": item.get("authors") or "",
                    "year": item.get("year"),
                    "venue": item.get("venue") or "",
                    "url": item.get("url") or "",
                    "pdfUrl": item.get("pdfUrl") or "",
                    "doi": item.get("doi") or "",
                    "citations": item.get("citations") or 0,
                    "pageStart": item.get("pageStart"),
                    "pageEnd": item.get("pageEnd"),
                    "section": item.get("section") or "",
                    "subsection": item.get("subsection") or "",
                    "quote": item.get("quote") or "",
                    "score": round(max(0.0, min(1.0, raw_score)), 6),
                    "vectorScore": round(float(item.get("vectorScore") or 0.0), 6),
                    "lexicalScore": round(float(item.get("lexicalScore") or 0.0), 6),
                    "rerankScore": (
                        round(float(rerank_score), 6) if rerank_score is not None else None
                    ),
                    "fusionScore": round(float(item.get("fusionScore") or 0.0), 6),
                    "embeddingModel": item.get("embeddingModel") or "",
                    "sourceType": item.get("sourceType") or "",
                    "contentHash": item.get("contentHash") or "",
                }
            )

        if not evidence and not degraded_reasons:
            degraded_reasons.append("no_matching_evidence")
        engine_parts = []
        if vector_rows:
            engine_parts.append("vector")
        if lexical_rows:
            engine_parts.append("lexical")
        if used_rerank:
            engine_parts.append("rerank")
        return {
            "query": cleaned,
            "evidence": evidence,
            "engine": "+".join(engine_parts) or "none",
            "embeddingModel": self.embedder.model,
            "rerankModel": self.reranker.model if used_rerank else "",
            "degraded": bool(degraded_reasons),
            "degradedReasons": degraded_reasons,
            "latencyMs": int((time.monotonic() - started) * 1000),
        }


def evidence_context(evidence: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for item in evidence:
        lines.append(f"[{item.get('refId')}] {item.get('title') or '未命名论文'}")
        meta: list[str] = []
        if item.get("year"):
            meta.append(f"年份 {item['year']}")
        if item.get("venue"):
            meta.append(f"载体 {item['venue']}")
        if item.get("pageStart"):
            page = str(item["pageStart"])
            if item.get("pageEnd") and item["pageEnd"] != item["pageStart"]:
                page = f"{page}-{item['pageEnd']}"
            meta.append(f"页码 {page}")
        if item.get("section"):
            meta.append(f"章节 {item['section']}")
        if item.get("subsection"):
            meta.append(str(item["subsection"]))
        if meta:
            lines.append("  " + "；".join(meta))
        quote = re.sub(r"\s+", " ", str(item.get("quote") or "")).strip()
        lines.append(f"  原文证据：{quote[:1800]}")
        lines.append("")
    return "\n".join(lines).strip()


def sanitize_answer_citations(
    answer: str,
    evidence: list[dict[str, Any]],
) -> tuple[str, list[str], list[str]]:
    valid_refs = [str(item.get("refId")) for item in evidence if item.get("refId")]
    valid_set = set(valid_refs)
    found = re.findall(r"\[(E\d+)\]", answer or "")
    invalid = list(dict.fromkeys(marker for marker in found if marker not in valid_set))
    cited = list(dict.fromkeys(marker for marker in found if marker in valid_set))

    def replace(match: re.Match[str]) -> str:
        marker = match.group(1)
        return f"[{marker}]" if marker in valid_set else ""

    sanitized = re.sub(r"\[(E\d+)\]", replace, answer or "")
    sanitized = re.sub(r"[ \t]{2,}", " ", sanitized).strip()
    return sanitized, cited, invalid
