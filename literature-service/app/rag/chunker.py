from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from .models import DocumentChunk, ParsedBlock

_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+(?:[-'][A-Za-z0-9_]+)*|[\u4e00-\u9fff]")
_SPACE_RE = re.compile(r"[ \t\f\v]+")
_BLANK_RE = re.compile(r"\n{3,}")
_SECTION_BOUNDARY_RE = re.compile(
    r"^\s*(?:\d+(?:\.\d+)*)?\s*(?:references|bibliography|参考文献)\s*$",
    re.IGNORECASE,
)


def clean_block_text(value: str) -> str:
    text = str(value or "").replace("\r\n", "\n").replace("\r", "\n")
    text = "".join(ch for ch in text if ch == "\n" or ch == "\t" or ch.isprintable())
    text = _SPACE_RE.sub(" ", text)
    text = _BLANK_RE.sub("\n\n", text)
    return "\n".join(line.strip() for line in text.splitlines()).strip()


def estimate_tokens(text: str) -> int:
    return len(_TOKEN_RE.findall(text or ""))


@dataclass(frozen=True)
class _Span:
    text: str
    start: int
    end: int
    page_start: int | None
    page_end: int | None
    section: str
    subsection: str
    block_type: str

    @property
    def token_count(self) -> int:
        return estimate_tokens(self.text)


def _split_long_text(
    text: str,
    base_offset: int,
    block: ParsedBlock,
    max_tokens: int,
) -> list[_Span]:
    tokens = list(_TOKEN_RE.finditer(text))
    if len(tokens) <= max_tokens:
        return [
            _Span(
                text=text,
                start=base_offset,
                end=base_offset + len(text),
                page_start=block.page_start,
                page_end=block.page_end,
                section=block.section,
                subsection=block.subsection,
                block_type=block.block_type,
            )
        ]
    spans: list[_Span] = []
    cursor = 0
    token_index = 0
    while token_index < len(tokens):
        start_char = tokens[token_index].start() if token_index else 0
        end_token_index = min(len(tokens), token_index + max_tokens)
        end_char = tokens[end_token_index - 1].end()
        if end_token_index < len(tokens):
            lookahead_end = min(len(text), end_char + 80)
            boundary = None
            for match in re.finditer(r"[。！？.!?;；\n]", text[end_char:lookahead_end]):
                boundary = end_char + match.end()
                break
            if boundary is not None:
                end_char = boundary
        fragment = text[start_char:end_char].strip()
        if fragment:
            leading = len(text[start_char:end_char]) - len(text[start_char:end_char].lstrip())
            spans.append(
                _Span(
                    text=fragment,
                    start=base_offset + start_char + leading,
                    end=base_offset + start_char + leading + len(fragment),
                    page_start=block.page_start,
                    page_end=block.page_end,
                    section=block.section,
                    subsection=block.subsection,
                    block_type=block.block_type,
                )
            )
        next_index = end_token_index
        while next_index < len(tokens) and tokens[next_index].start() < end_char:
            next_index += 1
        token_index = max(end_token_index, next_index)
        cursor = end_char
        if cursor >= len(text):
            break
    return spans


def _tail_by_tokens(text: str, max_tokens: int) -> str:
    if max_tokens <= 0:
        return ""
    matches = list(_TOKEN_RE.finditer(text))
    if len(matches) <= max_tokens:
        return text
    start = matches[-max_tokens].start()
    return text[start:].strip()


def build_document_text(blocks: tuple[ParsedBlock, ...] | list[ParsedBlock]) -> list[_Span]:
    spans: list[_Span] = []
    offset = 0
    for block in blocks:
        text = clean_block_text(block.text)
        if not text:
            continue
        if spans:
            offset += 2
        leading = len(text) - len(text.lstrip())
        start = offset + leading
        end = start + len(text.strip())
        spans.append(
            _Span(
                text=text.strip(),
                start=start,
                end=end,
                page_start=block.page_start,
                page_end=block.page_end,
                section=block.section,
                subsection=block.subsection,
                block_type=block.block_type,
            )
        )
        offset = end
    return spans


def split_blocks(
    blocks: tuple[ParsedBlock, ...] | list[ParsedBlock],
    *,
    max_tokens: int = 800,
    overlap_tokens: int = 100,
) -> list[DocumentChunk]:
    max_tokens = max(16, int(max_tokens))
    overlap_tokens = max(0, min(int(overlap_tokens), max_tokens // 2))
    spans: list[_Span] = []
    for block in blocks:
        text = clean_block_text(block.text)
        if not text:
            continue
        base_offset = sum(len(item.text) + 2 for item in spans)
        spans.extend(_split_long_text(text, base_offset, block, max_tokens))

    groups: list[list[_Span]] = []
    current: list[_Span] = []
    current_tokens = 0
    current_section = ""

    def flush() -> None:
        nonlocal current, current_tokens, current_section
        if current:
            groups.append(current)
        current = []
        current_tokens = 0
        current_section = ""

    for span in spans:
        section_key = f"{span.section}|{span.subsection}"
        if current and section_key != current_section:
            flush()
        if current and current_tokens + span.token_count > max_tokens:
            flush()
        if not current:
            current_section = section_key
        current.append(span)
        current_tokens += span.token_count
        if current_tokens >= max_tokens:
            flush()
    flush()

    chunks: list[DocumentChunk] = []
    previous_raw = ""
    previous_section = ""
    previous_start = 0
    for index, group in enumerate(groups):
        raw_content = "\n\n".join(item.text for item in group).strip()
        if not raw_content:
            continue
        section = next((item.section for item in group if item.section), "")
        subsection = next((item.subsection for item in group if item.subsection), "")
        char_start = group[0].start
        char_end = group[-1].end
        content = raw_content
        if overlap_tokens and previous_raw and section == previous_section:
            tail = _tail_by_tokens(previous_raw, overlap_tokens)
            if tail and tail != raw_content:
                content = f"{tail}\n{raw_content}"
                char_start = max(previous_start, char_start - len(tail))
        page_values = [
            page
            for item in group
            for page in (item.page_start, item.page_end)
            if page is not None
        ]
        page_start = min(
            [item.page_start for item in group if item.page_start is not None],
            default=None,
        )
        page_end = max(
            [item.page_end for item in group if item.page_end is not None],
            default=None,
        )
        if page_start is None and page_values:
            page_start = min(page_values)
        if page_end is None and page_values:
            page_end = max(page_values)
        digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
        chunks.append(
            DocumentChunk(
                index=len(chunks),
                content=content,
                token_count=estimate_tokens(content),
                page_start=page_start,
                page_end=page_end,
                section=section,
                subsection=subsection,
                char_start=max(0, char_start),
                char_end=max(char_start, char_end),
                content_hash=digest,
                metadata={
                    "blockTypes": sorted({item.block_type for item in group}),
                    "pageCount": len(page_values),
                },
            )
        )
        previous_raw = raw_content
        previous_section = section
        previous_start = group[0].start
    return chunks


def is_reference_heading(text: str) -> bool:
    return bool(_SECTION_BOUNDARY_RE.match(text or ""))
