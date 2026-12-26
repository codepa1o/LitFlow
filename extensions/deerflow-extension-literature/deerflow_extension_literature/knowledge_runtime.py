from __future__ import annotations

import re
from collections.abc import Mapping
from contextvars import ContextVar, Token
from copy import deepcopy
from typing import Any

LITFLOW_KNOWLEDGE_MODE_KEY = "litflow_knowledge_mode"
LITFLOW_RAG_CONTEXT_KEY = "litflow_rag_context"
LITFLOW_RAG_METADATA_KEY = "litflow_rag"

_CITATION_RE = re.compile(r"\[(E\d+)\]")
_CURRENT_METADATA: ContextVar[dict[str, Any] | None] = ContextVar(
    "litflow_rag_event_metadata",
    default=None,
)


def bind_litflow_rag_metadata(
    metadata: Mapping[str, Any] | None,
) -> Token[dict[str, Any] | None]:
    """为当前模型调用绑定最终回答需要携带的知识库证据。"""
    value = deepcopy(dict(metadata)) if metadata is not None else None
    return _CURRENT_METADATA.set(value)


def reset_litflow_rag_metadata(token: Token[dict[str, Any] | None]) -> None:
    _CURRENT_METADATA.reset(token)


def current_litflow_rag_metadata() -> dict[str, Any] | None:
    return _CURRENT_METADATA.get()


def _sanitize_text(text: str, valid_refs: set[str]) -> tuple[str, list[str], list[str]]:
    found = _CITATION_RE.findall(text)
    cited = list(dict.fromkeys(ref for ref in found if ref in valid_refs))
    invalid = list(dict.fromkeys(ref for ref in found if ref not in valid_refs))

    def replace(match: re.Match[str]) -> str:
        ref = match.group(1)
        return match.group(0) if ref in valid_refs else ""

    sanitized = _CITATION_RE.sub(replace, text)
    sanitized = re.sub(r"[ \t]{2,}", " ", sanitized).strip()
    sanitized = re.sub(r"[ \t]+([，。；：！？、,.!?;:])", r"\1", sanitized)
    return sanitized, cited, invalid


def _sanitize_content(
    content: Any,
    valid_refs: set[str],
) -> tuple[Any, list[str], list[str]]:
    cited: list[str] = []
    invalid: list[str] = []
    if isinstance(content, str):
        sanitized, cited, invalid = _sanitize_text(content, valid_refs)
        return sanitized, cited, invalid
    if isinstance(content, list):
        output: list[Any] = []
        for part in content:
            if not isinstance(part, Mapping):
                output.append(part)
                continue
            updated = dict(part)
            text_key = "text" if isinstance(updated.get("text"), str) else "content"
            if isinstance(updated.get(text_key), str):
                sanitized, part_cited, part_invalid = _sanitize_text(
                    updated[text_key],
                    valid_refs,
                )
                updated[text_key] = sanitized
                cited.extend(part_cited)
                invalid.extend(part_invalid)
            output.append(updated)
        return output, list(dict.fromkeys(cited)), list(dict.fromkeys(invalid))
    return content, cited, invalid


def _enrich_content(
    content: Mapping[str, Any],
    current: Mapping[str, Any] | None,
) -> dict[str, Any]:
    if not current or current.get("enabled") is not True:
        return dict(content)

    metadata = deepcopy(current)
    evidence = [
        dict(item)
        for item in metadata.get("evidence") or []
        if isinstance(item, Mapping)
    ]
    valid_refs = {
        str(item.get("refId"))
        for item in evidence
        if item.get("refId")
    }
    sanitized_content, cited, invalid = _sanitize_content(
        content.get("content"),
        valid_refs,
    )
    reasons = [
        str(reason)
        for reason in metadata.get("degradedReasons") or []
        if isinstance(reason, str) and reason
    ]
    if not evidence:
        citation_status = "no_evidence"
    elif not cited:
        citation_status = "missing"
        if "answer_has_no_valid_citation" not in reasons:
            reasons.append("answer_has_no_valid_citation")
    elif invalid:
        citation_status = "invalid_removed"
        if "invalid_citations_removed" not in reasons:
            reasons.append("invalid_citations_removed")
    else:
        citation_status = "valid"

    metadata.update(
        {
            "evidence": evidence,
            "evidenceCount": len(evidence),
            "citedRefIds": cited,
            "invalidCitations": invalid,
            "citationStatus": citation_status,
            "degraded": bool(metadata.get("degraded")) or citation_status in {
                "missing",
                "invalid_removed",
            },
            "degradedReasons": list(dict.fromkeys(reasons)),
        }
    )
    updated = dict(content)
    updated["content"] = sanitized_content
    additional_kwargs = dict(updated.get("additional_kwargs") or {})
    additional_kwargs[LITFLOW_RAG_METADATA_KEY] = metadata
    updated["additional_kwargs"] = additional_kwargs
    return updated


def enrich_litflow_ai_event(content: Mapping[str, Any]) -> dict[str, Any]:
    """为最终的 AI 消息事件补充证据并清理模型编造的引用标记。"""
    return _enrich_content(content, current_litflow_rag_metadata())


def enrich_litflow_ai_message(message: Any, metadata: Mapping[str, Any]) -> Any:
    """把知识库证据附着到最终 AIMessage，供历史消息和刷新后渲染。"""
    original = message.model_dump()
    updated = _enrich_content(original, metadata)
    updates: dict[str, Any] = {}
    if updated.get("content") != original.get("content"):
        updates["content"] = updated.get("content")
    if updated.get("additional_kwargs") != original.get("additional_kwargs"):
        updates["additional_kwargs"] = updated.get("additional_kwargs")
    return message.model_copy(update=updates) if updates else message
