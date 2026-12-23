from __future__ import annotations

import json
import math
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from .config import Settings
from .dataset import LiteratureDataset, clean_text


@dataclass(frozen=True)
class LlmConfig:
    api_key: str
    base_url: str
    chat_url: str
    model: str
    max_tokens: int
    temperature: float
    timeout_seconds: float

    @property
    def configured(self) -> bool:
        return bool(self.api_key.strip())

    @property
    def endpoint(self) -> str:
        if self.chat_url:
            return self.chat_url
        return self.base_url.rstrip("/") + "/v1/chat/completions"


def _read_properties(path: Path | None) -> dict[str, str]:
    if path is None or not path.is_file():
        return {}
    result: dict[str, str] = {}
    try:
        for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            result[key.strip()] = value.strip()
    except OSError:
        return {}
    return result


def load_llm_config(settings: Settings) -> LlmConfig:
    props = _read_properties(settings.llm_config_path)

    def pick(env_names: tuple[str, ...], prop_names: tuple[str, ...], default: str = "") -> str:
        for name in env_names:
            value = os.getenv(name)
            if value is not None and value.strip():
                return value.strip()
        for name in prop_names:
            value = props.get(name)
            if value and value.strip():
                return value.strip()
        return default

    api_key = pick(
        ("DEEPSEEK_API_KEY", "OPENAI_API_KEY", "LLM_API_KEY"),
        ("openai.api.key", "api.key", "OPENAI_API_KEY"),
    )
    base_url = pick(
        ("LLM_BASE_URL",),
        ("llm.base.url",),
        "https://api.openai.com",
    ).rstrip("/")
    chat_url = pick(("LLM_CHAT_URL",), ("llm.chat.url",))
    model = pick(("LLM_MODEL",), ("llm.model",), "gpt-4o-mini")
    max_tokens = int(
        pick(("LLM_MAX_TOKENS",), ("llm.max.tokens",), "2048") or "2048"
    )
    try:
        temperature = float(
            pick(("LLM_TEMPERATURE",), ("llm.temperature",), "0.25") or "0.25"
        )
    except ValueError:
        temperature = 0.25
    return LlmConfig(
        api_key=api_key,
        base_url=base_url,
        chat_url=chat_url,
        model=model,
        max_tokens=max(512, min(max_tokens, 8192)),
        temperature=max(0.0, min(temperature, 1.0)),
        timeout_seconds=settings.llm_timeout_seconds,
    )


def evidence_rows(papers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for index, paper in enumerate(papers, start=1):
        rows.append(
            {
                "refId": f"S{index}",
                "id": paper.get("id", ""),
                "title": paper.get("title", ""),
                "year": paper.get("year"),
                "authors": paper.get("authors", ""),
                "venue": paper.get("venue", ""),
                "source": paper.get("source", ""),
                "url": paper.get("url", ""),
                "citations": paper.get("citations", 0),
                "topicName": paper.get("topicName", ""),
                "abstractSnippet": paper.get("abstract", ""),
            }
        )
    return rows


def _system_prompt() -> str:
    return (
        "You are a rigorous scientific review assistant. Build an evidence-grounded survey "
        "from the supplied paper records only. Do not invent papers, results, metrics or "
        "citations. Cite evidence inline with markers such as [S1] or [S2]. Return ONLY "
        "one JSON object with this shape:\n"
        '{"title":"string","abstract":"string","sections":[{"heading":"string",'
        '"summary":"string","points":["string"],"paperRefs":["S1"]}],'
        '"gaps":["string"],"references":["S1","S2"]}\n'
        "Write 3 to 5 sections covering background, representative methods, comparison, "
        "limitations and future directions. Keep claims proportional to the evidence."
    )


def _user_prompt(
    topic: str,
    focus: str,
    style: str,
    rows: list[dict[str, Any]],
    fulltext_evidence: list[dict[str, Any]] | None = None,
) -> str:
    lines = [
        f"研究主题：{topic}",
        f"综述风格：{style or '综合综述'}",
    ]
    if focus:
        lines.append(f"重点关注：{focus}")
    lines.append("")
    lines.append("可使用的唯一文献证据：")
    for row in rows:
        lines.append(f"[{row['refId']}] {row['title']}")
        meta = []
        if row.get("year"):
            meta.append(f"年份 {row['year']}")
        if row.get("venue"):
            meta.append(f"载体 {row['venue']}")
        if row.get("citations") is not None:
            meta.append(f"引用 {row['citations']}")
        if meta:
            lines.append("  " + "；".join(meta))
        abstract = clean_text(row.get("abstractSnippet"))
        if len(abstract) > 520:
            abstract = abstract[:520] + "…"
        if abstract:
            lines.append(f"  摘要：{abstract}")
        lines.append("")
    if fulltext_evidence:
        lines.append("全文证据片段（引用时仍使用论文编号 [S1]、[S2] 等）：")
        for item in fulltext_evidence:
            meta_parts: list[str] = []
            if item.get("pageStart"):
                page = f"p.{item['pageStart']}"
                if item.get("pageEnd") and item["pageEnd"] != item["pageStart"]:
                    page += f"-{item['pageEnd']}"
                meta_parts.append(page)
            if item.get("section"):
                meta_parts.append(f"章节：{item['section']}")
            if item.get("subsection"):
                meta_parts.append(str(item["subsection"]))
            suffix = f"（{'；'.join(meta_parts)}）" if meta_parts else ""
            quote = clean_text(item.get("quote"))
            if len(quote) > 1400:
                quote = quote[:1400] + "…"
            lines.append(
                f"[{item.get('refId')}] {item.get('title') or '未命名论文'}{suffix}"
            )
            lines.append(f"  原文：{quote}")
            lines.append("")
    lines.append("请基于以上证据生成 JSON 结构化综述，引用标记必须与 refId 对应。")
    return "\n".join(lines).strip()


def _evidence_only_structure(
    topic: str,
    rows: list[dict[str, Any]],
    gap: str,
) -> dict[str, Any]:
    sections = []
    if rows:
        sections.append(
            {
                "heading": "代表文献证据",
                "summary": "当前返回的是本地证据整理结果，尚未经过大模型综合。",
                "points": [
                    f"[{row['refId']}] {row['title']}（{row.get('year') or '年份未知'}）"
                    for row in rows[:8]
                ],
                "paperRefs": [row["refId"] for row in rows[:8]],
            }
        )
    return {
        "title": f"{topic} 研究综述",
        "abstract": "基于本地文献数据整理的主题证据草稿。",
        "sections": sections,
        "gaps": [gap],
        "references": [row["refId"] for row in rows],
    }


def _render_markdown(structured: dict[str, Any], rows: list[dict[str, Any]]) -> str:
    by_ref = {row["refId"]: row for row in rows}
    lines = [f"# {structured.get('title') or '研究综述'}", ""]
    abstract = clean_text(structured.get("abstract"))
    if abstract:
        lines.extend([f"> {abstract}", ""])
    for section in structured.get("sections", []):
        lines.extend([f"## {clean_text(section.get('heading')) or '未命名章节'}", ""])
        summary = clean_text(section.get("summary"))
        if summary:
            lines.extend([summary, ""])
        for point in section.get("points", []):
            cleaned = clean_text(point)
            if cleaned:
                lines.append(f"- {cleaned}")
        if section.get("points"):
            lines.append("")
    gaps = [clean_text(item) for item in structured.get("gaps", []) if clean_text(item)]
    if gaps:
        lines.extend(["## 证据缺口与局限", ""])
        lines.extend(f"- {gap}" for gap in gaps)
        lines.append("")
    references = structured.get("references", [])
    if references:
        lines.extend(["## 参考文献", ""])
        for ref in references:
            row = by_ref.get(ref)
            if not row:
                continue
            url = row.get("url") or ""
            title = row.get("title") or "Untitled"
            year = row.get("year") or ""
            suffix = f" {year}" if year else ""
            if url:
                lines.append(f"- [{ref}] {title}{suffix} — {url}")
            else:
                lines.append(f"- [{ref}] {title}{suffix}")
    return "\n".join(lines).strip()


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


def _normalize_structure(
    raw: dict[str, Any],
    topic: str,
    rows: list[dict[str, Any]],
) -> dict[str, Any]:
    valid_refs = {row["refId"] for row in rows}
    sections: list[dict[str, Any]] = []
    raw_sections = raw.get("sections")
    if isinstance(raw_sections, list):
        for section in raw_sections[:8]:
            if not isinstance(section, dict):
                continue
            points = section.get("points")
            if not isinstance(points, list):
                points = []
            refs = section.get("paperRefs")
            if not isinstance(refs, list):
                refs = []
            sections.append(
                {
                    "heading": clean_text(section.get("heading")) or "章节",
                    "summary": clean_text(section.get("summary")),
                    "points": [clean_text(item) for item in points if clean_text(item)][:8],
                    "paperRefs": [str(ref) for ref in refs if str(ref) in valid_refs],
                }
            )
    gaps = raw.get("gaps")
    if not isinstance(gaps, list):
        gaps = []
    references = raw.get("references")
    if not isinstance(references, list):
        references = []
    normalized_references = [str(ref) for ref in references if str(ref) in valid_refs]
    if not normalized_references:
        normalized_references = [row["refId"] for row in rows]
    return {
        "title": clean_text(raw.get("title")) or f"{topic} 研究综述",
        "abstract": clean_text(raw.get("abstract")),
        "sections": sections,
        "gaps": [clean_text(item) for item in gaps if clean_text(item)][:8],
        "references": normalized_references,
    }


async def _chat_completion(config: LlmConfig, system_prompt: str, user_prompt: str) -> str:
    payload = {
        "model": config.model,
        "temperature": config.temperature,
        "max_tokens": config.max_tokens,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    headers = {
        "Authorization": f"Bearer {config.api_key}",
        "Content-Type": "application/json",
    }
    timeout = httpx.Timeout(config.timeout_seconds, connect=6.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        response = await client.post(config.endpoint, headers=headers, json=payload)
    if response.status_code < 200 or response.status_code >= 300:
        excerpt = response.text[:300].replace("\n", " ")
        raise RuntimeError(f"LLM request failed with HTTP {response.status_code}: {excerpt}")
    body = response.json()
    choices = body.get("choices")
    if not isinstance(choices, list) or not choices:
        raise RuntimeError("LLM response contained no choices")
    message = choices[0].get("message") if isinstance(choices[0], dict) else None
    content = message.get("content") if isinstance(message, dict) else ""
    return str(content or "")


async def chat_completion(config: LlmConfig, system_prompt: str, user_prompt: str) -> str:
    """供 RAG 问答复用的 LLM 调用入口。"""

    return await _chat_completion(config, system_prompt, user_prompt)


async def generate_survey(
    dataset: LiteratureDataset,
    llm: LlmConfig,
    *,
    topic: str,
    k: int = 8,
    focus: str = "",
    style: str = "comprehensive",
    fulltext_evidence: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    cleaned_topic = clean_text(topic)
    k = max(1, min(k, 15))
    if not cleaned_topic:
        raise ValueError("topic must not be empty")
    context = dataset.build_context(cleaned_topic, k)
    papers = context["papers"]
    rows = evidence_rows(papers)
    enriched_evidence: list[dict[str, Any]] = []
    row_by_paper = {str(row.get("id") or ""): row for row in rows if row.get("id")}
    for item in (fulltext_evidence or [])[:20]:
        if not isinstance(item, dict):
            continue
        paper_id = str(item.get("paperId") or item.get("paper_id") or "").strip()
        row = row_by_paper.get(paper_id)
        if row is None and paper_id:
            row = {
                "refId": f"S{len(rows) + 1}",
                "id": paper_id,
                "title": item.get("title") or "",
                "year": item.get("year"),
                "authors": item.get("authors") or "",
                "venue": item.get("venue") or "",
                "source": "",
                "url": item.get("url") or item.get("pdfUrl") or "",
                "citations": item.get("citations") or 0,
                "topicName": "",
                "abstractSnippet": "",
            }
            rows.append(row)
            row_by_paper[paper_id] = row
        if row is None:
            continue
        enriched_evidence.append(
            {
                **item,
                "refId": row["refId"],
            }
        )
    user_prompt = _user_prompt(
        cleaned_topic,
        clean_text(focus),
        clean_text(style),
        rows,
        enriched_evidence,
    )
    system_prompt = _system_prompt()
    error = ""
    dry_run = True
    if not rows:
        structured = _evidence_only_structure(
            cleaned_topic, rows, "未检索到代表论文，无法展开综述。"
        )
        markdown = _render_markdown(structured, rows)
        return {
            "topic": cleaned_topic,
            "dryRun": True,
            "model": llm.model,
            "error": "",
            "draftMarkdown": markdown,
            "promptForCopy": user_prompt,
            "structured": structured,
            "papers": rows,
            "fulltextEvidence": enriched_evidence,
            "ragAugmented": bool(enriched_evidence),
        }
    if not llm.configured:
        structured = _evidence_only_structure(
            cleaned_topic,
            rows,
            "未配置 LLM API Key，当前为证据整理模式；配置后可生成综合论述。",
        )
        markdown = (
            "> 当前未配置 LLM，以下内容为本地证据整理与可复制的提示词草稿。\n\n"
            + _render_markdown(structured, rows)
        )
        return {
            "topic": cleaned_topic,
            "dryRun": True,
            "model": llm.model,
            "error": "",
            "draftMarkdown": markdown,
            "promptForCopy": user_prompt,
            "structured": structured,
            "papers": rows,
            "fulltextEvidence": enriched_evidence,
            "ragAugmented": bool(enriched_evidence),
        }
    try:
        raw = await _chat_completion(llm, system_prompt, user_prompt)
        parsed = _extract_json(raw)
        if parsed is not None:
            structured = _normalize_structure(parsed, cleaned_topic, rows)
            markdown = _render_markdown(structured, rows)
            dry_run = False
        else:
            structured = _evidence_only_structure(
                cleaned_topic,
                rows,
                "模型返回内容不是可解析的结构化 JSON，已保留原始文本供检查。",
            )
            markdown = (
                "> 模型返回内容未能解析为结构化 JSON，以下为原始输出。\n\n"
                + raw.strip()
                + "\n\n---\n\n"
                + _render_markdown(structured, rows)
            )
            error = "模型返回内容不符合 JSON 结构约束"
            dry_run = True
    except Exception as exc:
        error = str(exc)
        structured = _evidence_only_structure(
            cleaned_topic,
            rows,
            f"LLM 调用未完成：{error}",
        )
        markdown = (
            f"> LLM 调用失败：{error}\n\n"
            "以下先返回本地证据草稿，稍后可重试生成。\n\n"
            + _render_markdown(structured, rows)
        )
        dry_run = True
    return {
        "topic": cleaned_topic,
        "dryRun": dry_run,
        "model": llm.model,
        "error": error,
        "draftMarkdown": markdown,
        "promptForCopy": user_prompt,
        "structured": structured,
        "papers": rows,
        "fulltextEvidence": enriched_evidence,
        "ragAugmented": bool(enriched_evidence),
    }
