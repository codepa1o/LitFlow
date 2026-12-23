from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ParsedBlock:
    text: str
    page_start: int | None = None
    page_end: int | None = None
    section: str = ""
    subsection: str = ""
    block_type: str = "text"
    level: int = 0


@dataclass(frozen=True)
class ParsedDocument:
    blocks: tuple[ParsedBlock, ...]
    parser: str
    parser_version: str = ""
    page_count: int = 0


@dataclass(frozen=True)
class DocumentChunk:
    index: int
    content: str
    token_count: int
    page_start: int | None
    page_end: int | None
    section: str
    subsection: str
    char_start: int
    char_end: int
    content_hash: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RagJob:
    id: str
    paper_id: str
    job_type: str
    status: str
    payload: dict[str, Any]
    priority: int = 100
    attempts: int = 0
    max_attempts: int = 8
    error: str = ""

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "RagJob":
        return cls(
            id=str(row.get("id") or ""),
            paper_id=str(row.get("paperId") or ""),
            job_type=str(row.get("jobType") or "index_document"),
            status=str(row.get("status") or "queued"),
            payload=dict(row.get("payload") or {}),
            priority=int(row.get("priority") or 100),
            attempts=int(row.get("attempts") or 0),
            max_attempts=int(row.get("maxAttempts") or 8),
            error=str(row.get("error") or ""),
        )
