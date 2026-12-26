from __future__ import annotations

import json
import re
from typing import Any

from ..dataset import clean_text
from ..survey import LlmConfig, chat_completion

DEFAULT_MATRIX_COLUMNS: tuple[dict[str, str], ...] = (
    {
        "key": "research_problem",
        "name": "研究问题",
        "description": "论文要解决的核心问题、任务定义和适用场景。",
    },
    {
        "key": "method",
        "name": "核心方法",
        "description": "方法的核心思想、关键步骤和相对已有工作的创新点。",
    },
    {
        "key": "datasets",
        "name": "数据集与基准",
        "description": "使用的数据集、基准、任务划分或数据构建方式。",
    },
    {
        "key": "baselines",
        "name": "对照方法",
        "description": "论文明确比较的基线、已有方法或消融设置。",
    },
    {
        "key": "results",
        "name": "主要结果",
        "description": "关键指标、结果方向、提升幅度及其对应的数据集和实验条件。",
    },
    {
        "key": "limitations",
        "name": "主要局限",
        "description": "作者明确说明或实验直接支持的局限，不推断未讨论内容。",
    },
    {
        "key": "reproducibility",
        "name": "复现资源",
        "description": "是否提供代码、数据、模型、配置或复现实验所需信息。",
    },
)

FALLBACK_KEYWORDS: dict[str, tuple[str, ...]] = {
    "research_problem": (
        "problem",
        "challenge",
        "aim",
        "objective",
        "we address",
        "task",
        "问题",
        "挑战",
        "目标",
    ),
    "method": (
        "method",
        "approach",
        "framework",
        "algorithm",
        "architecture",
        "we propose",
        "方法",
        "框架",
        "算法",
    ),
    "datasets": (
        "dataset",
        "benchmark",
        "corpus",
        "experimental setup",
        "数据",
        "基准",
        "语料",
    ),
    "baselines": (
        "baseline",
        "compare",
        "comparison",
        "we compare",
        "对照",
        "基线",
        "比较",
    ),
    "results": (
        "result",
        "performance",
        "accuracy",
        "f1",
        "improve",
        "outperform",
        "结果",
        "性能",
        "准确率",
        "提升",
    ),
    "limitations": (
        "limitation",
        "limitations",
        "drawback",
        "future work",
        "remains",
        "局限",
        "不足",
        "未来工作",
    ),
    "reproducibility": (
        "code",
        "github",
        "dataset is available",
        "open source",
        "reproduc",
        "代码",
        "开源",
        "复现",
    ),
}


def normalize_columns(
    custom_fields: list[str] | None = None,
) -> list[dict[str, str]]:
    columns = [dict(item) for item in DEFAULT_MATRIX_COLUMNS]
    existing = {item["key"] for item in columns}
    for index, raw_name in enumerate(custom_fields or [], start=1):
        name = clean_text(raw_name)[:80]
        if not name:
            continue
        key = f"custom_{index}"
        while key in existing:
            key += "_x"
        existing.add(key)
        columns.append(
            {
                "key": key,
                "name": name,
                "description": f"用户补充字段：{name}",
            }
        )
    return columns[:12]


def select_matrix_chunks(
    chunks: list[dict[str, Any]],
    *,
    max_chunks: int = 24,
    max_chars_per_chunk: int = 1400,
) -> list[dict[str, Any]]:
    """均匀采样首尾和中间章节，避免长论文只抽取到引言或参考文献。"""

    cleaned = [
        {
            **chunk,
            "content": clean_text(chunk.get("content"))[:max_chars_per_chunk],
        }
        for chunk in chunks
        if clean_text(chunk.get("content"))
    ]
    if len(cleaned) <= max_chunks:
        return cleaned
    if max_chunks <= 1:
        return cleaned[:max_chunks]
    indexes: list[int] = []
    for position in range(max_chunks):
        index = round(position * (len(cleaned) - 1) / (max_chunks - 1))
        if index not in indexes:
            indexes.append(index)
    return [cleaned[index] for index in indexes]


def _chunk_ref_map(chunks: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {
        f"C{index}": chunk
        for index, chunk in enumerate(chunks, start=1)
    }


def _evidence_from_chunk(ref_id: str, chunk: dict[str, Any]) -> dict[str, Any]:
    return {
        "chunkId": str(chunk.get("id") or ""),
        "paperId": str(chunk.get("paper_id") or ""),
        "pageStart": chunk.get("page_start"),
        "pageEnd": chunk.get("page_end"),
        "section": str(chunk.get("section") or ""),
        "subsection": str(chunk.get("subsection") or ""),
        "quote": clean_text(chunk.get("content"))[:1800],
    }


def _extract_json(raw: str) -> dict[str, Any] | None:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.I)
        text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        value = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


def parse_matrix_response(
    raw: str,
    *,
    columns: list[dict[str, str]],
    chunks: list[dict[str, Any]],
    paper_id: str,
) -> list[dict[str, Any]]:
    payload = _extract_json(raw) or {}
    raw_cells = payload.get("cells")
    if not isinstance(raw_cells, dict):
        raw_cells = {}
    ref_map = _chunk_ref_map(chunks)
    parsed: list[dict[str, Any]] = []
    for column in columns:
        key = column["key"]
        raw_cell = raw_cells.get(key)
        if not isinstance(raw_cell, dict):
            parsed.append(
                {
                    "columnKey": key,
                    "value": "",
                    "status": "insufficient",
                    "confidence": "",
                    "note": "模型未返回该字段。",
                    "evidence": [],
                }
            )
            continue
        refs = raw_cell.get("evidence")
        if isinstance(refs, str):
            refs = re.findall(r"C\d+", refs)
        if not isinstance(refs, list):
            refs = []
        valid_refs: list[str] = []
        for value in refs:
            match = re.search(r"C\d+", str(value))
            ref_id = match.group(0) if match else ""
            if ref_id in ref_map and ref_id not in valid_refs:
                valid_refs.append(ref_id)
        value = clean_text(raw_cell.get("value"))[:12000]
        confidence = clean_text(raw_cell.get("confidence")).lower()
        if confidence not in {"high", "medium", "low"}:
            confidence = ""
        note = clean_text(
            raw_cell.get("note")
            or raw_cell.get("rationale")
            or raw_cell.get("reason")
        )[:2000]
        if not valid_refs or not value:
            parsed.append(
                {
                    "columnKey": key,
                    "value": "",
                    "status": "insufficient",
                    "confidence": "",
                    "note": note or "没有找到可直接引用的原文证据。",
                    "evidence": [],
                }
            )
            continue
        evidence: list[dict[str, Any]] = []
        for ref_id in valid_refs[:5]:
            item = _evidence_from_chunk(ref_id, ref_map[ref_id])
            item["paperId"] = paper_id
            evidence.append(item)
        parsed.append(
            {
                "columnKey": key,
                "value": value,
                "status": "unverified",
                "confidence": confidence,
                "note": note,
                "evidence": evidence,
            }
        )
    return parsed


def build_matrix_prompt(
    *,
    research_question: str,
    paper_title: str,
    columns: list[dict[str, str]],
    chunks: list[dict[str, Any]],
) -> tuple[str, str]:
    system_prompt = (
        "你是严谨的科研证据抽取助手。只能使用用户提供的论文片段，不得补充外部知识。"
        "请严格返回 JSON，格式为："
        '{"cells":{"字段key":{"value":"结构化中文结论","evidence":["C1"],'
        '"confidence":"high|medium|low","note":"边界条件或缺失说明"}}}。'
        "每个非空字段必须至少引用一个有效片段编号；找不到证据时返回空字符串、"
        "空 evidence 数组，并在 note 说明资料不足。不要把不同数据集、基线或实验设置"
        "的结果合并成无条件结论。数字结果要保留对应的数据集、指标和比较对象。"
        "不要因为论文没有提到某项就推断其不存在。"
    )
    column_lines = [
        f"- {column['key']}（{column['name']}）：{column.get('description', '')}"
        for column in columns
    ]
    chunk_lines = []
    for index, chunk in enumerate(chunks, start=1):
        location = []
        section = clean_text(chunk.get("section"))
        subsection = clean_text(chunk.get("subsection"))
        if section:
            location.append(section)
        if subsection:
            location.append(subsection)
        if chunk.get("page_start"):
            page = f"p.{chunk['page_start']}"
            if chunk.get("page_end") and chunk.get("page_end") != chunk.get("page_start"):
                page += f"-{chunk['page_end']}"
            location.append(page)
        label = f" [{' / '.join(location)}]" if location else ""
        chunk_lines.append(
            f"[C{index}]{label}\n{clean_text(chunk.get('content'))[:1400]}"
        )
    user_prompt = "\n".join(
        [
            f"研究问题：{research_question or '对比这些论文的研究设计、方法、证据与局限'}",
            f"当前论文：{paper_title}",
            "需要抽取的字段：",
            *column_lines,
            "论文证据片段：",
            *chunk_lines,
        ]
    )
    return system_prompt, user_prompt


def fallback_matrix_cells(
    *,
    columns: list[dict[str, str]],
    chunks: list[dict[str, Any]],
    paper_id: str,
) -> list[dict[str, Any]]:
    """LLM 不可用时只返回可定位原文摘录，不伪造结构化结论。"""

    cells: list[dict[str, Any]] = []
    for column in columns:
        key = column["key"]
        keywords = FALLBACK_KEYWORDS.get(key)
        if keywords is None:
            keywords = tuple(
                token.lower()
                for token in re.findall(r"[\w\u4e00-\u9fff]{2,}", column["name"])
            )
        scored: list[tuple[int, int, dict[str, Any]]] = []
        for index, chunk in enumerate(chunks):
            haystack = " ".join(
                [
                    str(chunk.get("section") or ""),
                    str(chunk.get("subsection") or ""),
                    str(chunk.get("content") or ""),
                ]
            ).lower()
            score = sum(2 if keyword in haystack else 0 for keyword in keywords)
            if key == "method" and any(
                word in str(chunk.get("section") or "").lower()
                for word in ("method", "approach", "methodology")
            ):
                score += 4
            if key == "limitations" and "limitation" in haystack:
                score += 6
            scored.append((score, -index, chunk))
        scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
        selected = [item[2] for item in scored[:2] if item[0] > 0]
        if not selected:
            cells.append(
                {
                    "columnKey": key,
                    "value": "",
                    "status": "insufficient",
                    "confidence": "",
                    "note": "未配置 LLM，且关键词规则没有定位到明确证据。",
                    "evidence": [],
                }
            )
            continue
        evidence = []
        for chunk in selected:
            item = _evidence_from_chunk("", chunk)
            item["paperId"] = paper_id
            evidence.append(item)
        cells.append(
            {
                "columnKey": key,
                "value": clean_text(selected[0].get("content"))[:1200],
                "status": "unverified",
                "confidence": "low",
                "note": "未配置 LLM，当前显示规则定位的原文摘录，需人工整理。",
                "evidence": evidence,
            }
        )
    return cells


async def extract_matrix_cells(
    *,
    llm: LlmConfig,
    research_question: str,
    paper_title: str,
    paper_id: str,
    columns: list[dict[str, str]],
    raw_chunks: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], str]:
    chunks = select_matrix_chunks(raw_chunks)
    if not chunks:
        return (
            [
                {
                    "columnKey": column["key"],
                    "value": "",
                    "status": "insufficient",
                    "confidence": "",
                    "note": "论文尚未建立全文索引。",
                    "evidence": [],
                }
                for column in columns
            ],
            "no-evidence",
        )
    if not llm.configured:
        return (
            fallback_matrix_cells(
                columns=columns,
                chunks=chunks,
                paper_id=paper_id,
            ),
            "rule-fallback",
        )
    system_prompt, user_prompt = build_matrix_prompt(
        research_question=research_question,
        paper_title=paper_title,
        columns=columns,
        chunks=chunks,
    )
    raw = await chat_completion(llm, system_prompt, user_prompt)
    cells = parse_matrix_response(
        raw,
        columns=columns,
        chunks=chunks,
        paper_id=paper_id,
    )
    # 模型输出完全无法解析时改回原文摘录，避免留下整行空白。
    if all(cell["status"] == "insufficient" for cell in cells):
        cells = fallback_matrix_cells(
            columns=columns,
            chunks=chunks,
            paper_id=paper_id,
        )
        return cells, f"{llm.model}-parse-fallback"
    return cells, llm.model
