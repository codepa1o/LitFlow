from __future__ import annotations

import importlib.metadata
import logging
import re
from pathlib import Path
from typing import Any

from .chunker import clean_block_text, is_reference_heading
from .config import RagConfig
from .models import ParsedBlock, ParsedDocument

logger = logging.getLogger(__name__)


def _package_version(*names: str) -> str:
    for name in names:
        try:
            return importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            continue
    return ""


def _page_from_block(block: dict[str, Any]) -> int | None:
    for key in ("page_no", "page_number", "page"):
        value = block.get(key)
        if isinstance(value, int) and value > 0:
            return value
    value = block.get("page_idx")
    if isinstance(value, int) and value >= 0:
        return value + 1
    return None


def _join_caption(value: Any) -> str:
    if isinstance(value, list):
        return " ".join(str(item).strip() for item in value if str(item).strip())
    return str(value or "").strip()


def content_list_to_blocks(content_list: list[dict[str, Any]]) -> tuple[ParsedBlock, ...]:
    blocks: list[ParsedBlock] = []
    current_section = ""
    current_subsection = ""
    in_references = False
    max_page = 0
    previous_emitted_text = ""
    for index, item in enumerate(content_list):
        if not isinstance(item, dict):
            continue
        raw_type = str(item.get("type") or item.get("block_type") or "text").lower()
        page = _page_from_block(item)
        if page:
            max_page = max(max_page, page)
        text = ""
        block_type = raw_type or "text"
        if raw_type in {"table", "table_body"}:
            caption = _join_caption(
                item.get("table_caption")
                or item.get("table_footnote")
                or item.get("caption")
            )
            body = str(
                item.get("table_body")
                or item.get("table")
                or item.get("content")
                or item.get("text")
                or ""
            )
            text = "\n".join(part for part in (caption, body) if part)
            block_type = "table"
        elif raw_type in {"equation", "formula", "interline_equation"}:
            text = str(
                item.get("latex")
                or item.get("equation")
                or item.get("text")
                or item.get("content")
                or ""
            )
            block_type = "equation"
        elif raw_type in {"image", "figure", "image_caption", "image_footnote"}:
            caption = _join_caption(
                item.get("image_caption")
                or item.get("img_caption")
                or item.get("caption")
                or item.get("text")
            )
            if caption:
                text = f"[Figure] {caption}"
            block_type = "image"
        elif raw_type in {"title", "heading"}:
            text = str(
                item.get("text")
                or item.get("content")
                or item.get("title")
                or ""
            )
            block_type = "heading"
        else:
            text = str(
                item.get("text")
                or item.get("content")
                or item.get("markdown")
                or ""
            )
        text = clean_block_text(text)
        if not text:
            continue
        next_item = (
            content_list[index + 1]
            if index + 1 < len(content_list)
            and isinstance(content_list[index + 1], dict)
            else {}
        )
        next_text = clean_block_text(
            next_item.get("text")
            or next_item.get("content")
            or next_item.get("markdown")
            or ""
        )
        if text == previous_emitted_text:
            continue
        previous_emitted_text = text
        duplicate_heading = (
            len(text) <= 180
            and text == next_text
            and not text.endswith((".", "。", "!", "?", "！", "？"))
        )
        numeric_heading = re.match(r"^(\d+(?:\.\d+)*)\s+\S", text)
        level = item.get("text_level") or item.get("level") or 0
        try:
            level = int(level)
        except (TypeError, ValueError):
            level = 0
        if duplicate_heading or (
            numeric_heading
            and len(text) <= 180
            and not text.endswith((".", "。", "!", "?", "！", "？"))
        ):
            block_type = "heading"
            if not level:
                level = (
                    1 + numeric_heading.group(1).count(".")
                    if numeric_heading
                    else 1
                )
        if block_type == "heading" or level > 0:
            if not level:
                level = 1
            if level == 1 or level == 0:
                if is_reference_heading(text):
                    current_section = "References"
                    current_subsection = ""
                    in_references = True
                    continue
                in_references = False
                current_section = text[:180]
                current_subsection = ""
            else:
                current_subsection = text[:180]
        if in_references:
            continue
        blocks.append(
            ParsedBlock(
                text=text,
                page_start=page,
                page_end=page,
                section=current_section,
                subsection=current_subsection,
                block_type=block_type,
                level=level,
            )
        )
    return tuple(blocks)


def _blocks_from_plain_text(text: str, page: int | None = None) -> tuple[ParsedBlock, ...]:
    blocks: list[ParsedBlock] = []
    paragraph: list[str] = []
    current_section = ""
    current_subsection = ""

    def flush_paragraph() -> None:
        if not paragraph:
            return
        cleaned = clean_block_text("\n".join(paragraph))
        paragraph.clear()
        if cleaned:
            blocks.append(
                ParsedBlock(
                    text=cleaned,
                    page_start=page,
                    page_end=page,
                    section=current_section,
                    subsection=current_subsection,
                    block_type="text",
                )
            )

    for raw_line in str(text or "").replace("\r\n", "\n").splitlines():
        line = raw_line.strip()
        if not line:
            flush_paragraph()
            continue
        heading = re.match(r"^(#{1,6})\s+(.+)$", line)
        if heading:
            flush_paragraph()
            level = len(heading.group(1))
            heading_text = clean_block_text(heading.group(2))
            if level <= 1:
                current_section = heading_text
                current_subsection = ""
            else:
                current_subsection = heading_text
            if heading_text:
                blocks.append(
                    ParsedBlock(
                        text=heading_text,
                        page_start=page,
                        page_end=page,
                        section=current_section,
                        subsection=current_subsection,
                        block_type="heading",
                        level=level,
                    )
                )
            continue
        paragraph.append(raw_line)
    flush_paragraph()
    return tuple(blocks)


class DocumentParser:
    def __init__(self, config: RagConfig) -> None:
        self.config = config

    def _parse_with_raganything_docling(self, path: Path) -> ParsedDocument | None:
        try:
            from raganything.parser import DoclingParser
        except Exception as exc:
            logger.info("RAG-Anything DoclingParser unavailable: %s", exc)
            return None
        parser = DoclingParser()
        if not parser.check_installation():
            logger.warning("Docling parser is not installed correctly")
            return None
        output_dir = self.config.storage_dir / "parsed" / path.stem
        content_list = parser.parse_pdf(
            path,
            output_dir=str(output_dir),
            method="auto",
        )
        blocks = content_list_to_blocks(content_list)
        page_count = max((block.page_end or 0 for block in blocks), default=0)
        if page_count > self.config.max_pages:
            raise ValueError(
                f"PDF has {page_count} pages, exceeding limit {self.config.max_pages}"
            )
        if not blocks:
            raise ValueError("Docling returned no textual blocks")
        return ParsedDocument(
            blocks=blocks,
            parser="rag-anything+docling",
            parser_version=_package_version("docling", "raganything"),
            page_count=page_count,
        )

    def _parse_with_docling_markdown(self, path: Path) -> ParsedDocument | None:
        try:
            from docling.document_converter import DocumentConverter
        except Exception as exc:
            logger.info("Docling direct API unavailable: %s", exc)
            return None
        converter = DocumentConverter()
        result = converter.convert(str(path))
        document = result.document
        markdown = document.export_to_markdown()
        blocks = _blocks_from_plain_text(markdown)
        if not blocks:
            raise ValueError("Docling returned no text")
        return ParsedDocument(
            blocks=blocks,
            parser="docling",
            parser_version=_package_version("docling"),
            page_count=0,
        )

    def _parse_with_pypdf(self, path: Path) -> ParsedDocument:
        try:
            from pypdf import PdfReader
        except Exception as exc:
            raise RuntimeError(
                "未安装 PDF 解析器；请安装 rag 依赖或上传可解析文本"
            ) from exc
        reader = PdfReader(str(path))
        page_count = len(reader.pages)
        if page_count > self.config.max_pages:
            raise ValueError(
                f"PDF has {page_count} pages, exceeding limit {self.config.max_pages}"
            )
        blocks: list[ParsedBlock] = []
        for index, page in enumerate(reader.pages, start=1):
            try:
                text = page.extract_text() or ""
            except Exception as exc:
                logger.warning("pypdf failed on page %s: %s", index, exc)
                text = ""
            blocks.extend(
                ParsedBlock(
                    text=block.text,
                    page_start=index,
                    page_end=index,
                    block_type="text",
                )
                for block in _blocks_from_plain_text(text, index)
            )
        if not blocks:
            raise ValueError("PDF 未提取到可用文本")
        return ParsedDocument(
            blocks=tuple(blocks),
            parser="pypdf",
            parser_version=_package_version("pypdf"),
            page_count=page_count,
        )

    def parse_pdf(self, path: Path) -> ParsedDocument:
        path = path.resolve()
        parser_name = self.config.parser.strip().lower()
        errors: list[str] = []
        if parser_name == "mineru":
            try:
                from raganything.parser import MineruParser

                mineru = MineruParser()
                if not mineru.check_installation():
                    raise RuntimeError(
                        "MinerU 3.x 未安装；请安装可选 MinerU 依赖，或改用 Docling/PyPDF"
                    )
                output_dir = self.config.storage_dir / "parsed" / path.stem
                content_list = mineru.parse_pdf(
                    path,
                    output_dir=str(output_dir),
                    method="auto",
                )
                blocks = content_list_to_blocks(content_list)
                if not blocks:
                    raise ValueError("MinerU returned no textual blocks")
                page_count = max((block.page_end or 0 for block in blocks), default=0)
                if page_count > self.config.max_pages:
                    raise ValueError(
                        f"PDF has {page_count} pages, exceeding limit {self.config.max_pages}"
                    )
                return ParsedDocument(
                    blocks=blocks,
                    parser="rag-anything+mineru",
                    parser_version=_package_version("mineru", "raganything"),
                    page_count=page_count,
                )
            except Exception as exc:
                errors.append(str(exc))
                logger.warning("MinerU parse unavailable or failed: %s", exc)
        if parser_name == "docling":
            for candidate in (
                self._parse_with_raganything_docling,
                self._parse_with_docling_markdown,
            ):
                try:
                    document = candidate(path)
                    if document is not None:
                        return document
                except Exception as exc:
                    errors.append(str(exc))
                    logger.warning("Docling parse attempt failed: %s", exc)
        try:
            return self._parse_with_pypdf(path)
        except Exception as exc:
            errors.append(str(exc))
        raise RuntimeError("; ".join(error for error in errors if error) or "PDF 解析失败")

    def parse_text_file(self, path: Path) -> ParsedDocument:
        text = path.read_text(encoding="utf-8", errors="replace")
        blocks = _blocks_from_plain_text(text)
        if not blocks:
            raise ValueError("文本文件内容为空")
        return ParsedDocument(
            blocks=blocks,
            parser="text",
            parser_version="",
            page_count=0,
        )
