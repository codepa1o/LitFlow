from __future__ import annotations

import json
from typing import Any

from ..database import make_content_hash, make_dedup_key, make_title_hash
from ..dataset import (
    clean_text,
    is_abstract_placeholder,
    safe_int,
    safe_year,
    split_authors,
    split_keywords,
)
from .topics import classify_paper, topic_name


def normalize_doi(value: Any) -> str:
    doi = clean_text(value).lower()
    for prefix in (
        "https://doi.org/",
        "http://doi.org/",
        "https://dx.doi.org/",
        "http://dx.doi.org/",
        "doi:",
    ):
        if doi.startswith(prefix):
            doi = doi[len(prefix) :].strip()
    return doi


def _as_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [item for item in split_keywords(value) if item]
    if isinstance(value, (list, tuple, set)):
        result: list[str] = []
        for item in value:
            cleaned = clean_text(item)
            if cleaned and cleaned not in result:
                result.append(cleaned)
        return result
    cleaned = clean_text(value)
    return [cleaned] if cleaned else []


def _as_authors(value: Any) -> list[str]:
    if isinstance(value, str):
        return split_authors(value)
    return _as_list(value)


def normalize_raw_paper(raw: dict[str, Any], *, default_source: str = "") -> dict[str, Any] | None:
    title = clean_text(raw.get("title"))
    if not title:
        return None
    abstract = clean_text(raw.get("abstract"))
    if is_abstract_placeholder(abstract):
        abstract = ""
    authors = _as_authors(raw.get("authors"))
    keywords = _as_list(raw.get("keywords"))
    doi = normalize_doi(raw.get("doi"))
    year = safe_year(raw.get("year"))
    citations = max(0, safe_int(raw.get("citations"), 0) or 0)
    source = clean_text(raw.get("source")) or clean_text(default_source) or "unknown"
    subdomain = clean_text(raw.get("subdomain"))
    affiliation = clean_text(raw.get("affiliation") or raw.get("affiliationText"))
    author_notes = clean_text(
        raw.get("author_relation_notes") or raw.get("authorRelationNotes")
    )
    topic_id, membership = classify_paper(title, abstract, keywords, subdomain)
    subdomain_name = subdomain if subdomain in {
        topic_name(topic_id),
        "未分类",
    } else topic_name(topic_id)
    authors_text = "; ".join(authors)
    keywords_text = ", ".join(keywords)
    dedup_key = make_dedup_key(title, year, doi)
    raw_payload = dict(raw)
    raw_payload["authors"] = authors
    raw_payload["keywords"] = keywords
    try:
        json.dumps(raw_payload, ensure_ascii=False)
    except TypeError:
        raw_payload = {
            key: str(value)
            for key, value in raw_payload.items()
            if isinstance(value, (str, int, float, bool, type(None)))
        }
    return {
        "doi": doi,
        "title": title,
        "title_hash": make_title_hash(title),
        "dedup_key": dedup_key,
        "abstract": abstract,
        "authors": authors_text,
        "authors_json": authors,
        "citations": citations,
        "source": source,
        "url": clean_text(raw.get("url")),
        "pdf_url": clean_text(raw.get("pdf_url")),
        "year": year,
        "keywords": keywords_text,
        "keywords_json": keywords,
        "venue": clean_text(raw.get("venue")),
        "affiliation": affiliation,
        "author_relation_notes": author_notes,
        "subdomain": subdomain_name,
        "content_hash": make_content_hash(title, abstract, authors_text, year),
        "raw_payload": raw_payload,
        "topic_id": topic_id,
        "membership": membership,
    }


def export_paper_dict(record: dict[str, Any]) -> dict[str, Any]:
    """Convert an internal record to the legacy papers_dataset.json shape."""

    return {
        "title": record.get("title", ""),
        "abstract": record.get("abstract", ""),
        "authors": record.get("authors", ""),
        "citations": record.get("citations", 0),
        "source": record.get("source", ""),
        "url": record.get("url", ""),
        "pdfUrl": record.get("pdf_url", ""),
        "year": record.get("year"),
        "affiliationText": record.get("affiliation", ""),
        "keywords": record.get("keywords", ""),
        "authorRelationNotes": record.get("author_relation_notes", ""),
        "venue": record.get("venue", ""),
        "subdomain": record.get("subdomain", ""),
        "doi": record.get("doi", ""),
    }
