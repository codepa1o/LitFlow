from __future__ import annotations

import json

import httpx

from app.research.citations import CitationEnricher, extract_seed_identities
from app.research.matrix import (
    fallback_matrix_cells,
    parse_matrix_response,
    select_matrix_chunks,
)


def _work(
    openalex_id: str,
    title: str,
    doi: str,
    citations: int,
    *,
    references: list[str] | None = None,
) -> dict:
    return {
        "id": f"https://openalex.org/{openalex_id}",
        "display_name": title,
        "doi": f"https://doi.org/{doi}",
        "publication_year": 2024,
        "cited_by_count": citations,
        "authorships": [
            {
                "author": {"display_name": "Ada Researcher"},
                "institutions": [{"display_name": "LitFlow Lab"}],
            }
        ],
        "keywords": [{"display_name": "retrieval"}],
        "primary_location": {
            "landing_page_url": f"https://example.org/{openalex_id}",
            "source": {"display_name": "Research Venue"},
        },
        "best_oa_location": {"pdf_url": f"https://example.org/{openalex_id}.pdf"},
        "referenced_works": references or [],
        "abstract_inverted_index": {"Useful": [0], "evidence": [1]},
    }


def test_citation_enricher_merges_backward_and_forward_relations() -> None:
    seed = {
        "paperId": "p-seed",
        "title": "Seed Paper",
        "doi": "10.1000/seed",
        "source": "OpenAlex",
        "rawPayload": {"id": "https://openalex.org/W100"},
    }
    referenced = _work("W200", "Foundational Work", "10.1000/foundation", 80)
    citing = _work("W200", "Foundational Work", "10.1000/foundation", 80)
    forward = _work("W300", "Later Evaluation", "10.1000/later", 12)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/works/W100":
            return httpx.Response(
                200,
                json=_work(
                    "W100",
                    "Seed Paper",
                    "10.1000/seed",
                    20,
                    references=[
                        "https://openalex.org/W200",
                        "https://openalex.org/W400",
                    ],
                ),
            )
        filters = request.url.params.get("filter", "")
        if filters.startswith("openalex_id:"):
            return httpx.Response(200, json={"results": [referenced]})
        if filters == "cites:W100":
            return httpx.Response(200, json={"results": [referenced, forward]})
        return httpx.Response(404, json={"error": "unexpected request"})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    enricher = CitationEnricher(client=client)
    progress_updates: list[dict] = []
    try:
        candidates, warnings = enricher.expand(
            seeds=[seed],
            direction="both",
            limit_per_seed=10,
            source="openalex",
            on_progress=progress_updates.append,
        )
        oversized_candidates, oversized_warnings = enricher.expand(
            seeds=[seed],
            direction="both",
            limit_per_seed=99999,
            source="openalex",
        )
    finally:
        enricher.close()

    assert warnings == []
    by_doi = {item["doi"]: item for item in candidates}
    assert set(by_doi) == {"10.1000/foundation", "10.1000/later"}
    assert set(by_doi["10.1000/foundation"]["relationTypes"]) == {
        "reference",
        "citing",
    }
    assert by_doi["10.1000/later"]["relationTypes"] == ["citing"]
    assert by_doi["10.1000/foundation"]["record"]["affiliation"] == "LitFlow Lab"
    assert by_doi["10.1000/foundation"]["record"]["pdf_url"].endswith(".pdf")
    assert len(oversized_candidates) == 2
    assert oversized_warnings == []
    assert any(item.get("stage") == "fetching_citations" for item in progress_updates)
    assert progress_updates[-1]["completedDirections"] == 2


def test_all_mode_paginates_openalex_citations() -> None:
    seed = {
        "paperId": "p-seed",
        "title": "Seed Paper",
        "source": "OpenAlex",
        "rawPayload": {"id": "https://openalex.org/W100"},
    }
    page_one = [
        _work("W201", "Citing One", "10.1000/one", 30),
        _work("W202", "Citing Two", "10.1000/two", 20),
    ]
    page_two = [_work("W203", "Citing Three", "10.1000/three", 10)]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/works/W100":
            return httpx.Response(
                200,
                json=_work("W100", "Seed Paper", "10.1000/seed", 5),
            )
        if request.url.params.get("filter") == "cites:W100":
            cursor = request.url.params.get("cursor")
            if cursor == "*":
                return httpx.Response(
                    200,
                    json={
                        "results": page_one,
                        "meta": {"count": 3, "next_cursor": "next-page"},
                    },
                )
            if cursor == "next-page":
                return httpx.Response(
                    200,
                    json={
                        "results": page_two,
                        "meta": {"count": 3, "next_cursor": None},
                    },
                )
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    enricher = CitationEnricher(client=client)
    progress_updates: list[dict] = []
    try:
        candidates, warnings = enricher.expand(
            seeds=[seed],
            direction="forward",
            limit_per_seed=None,
            source="openalex",
            on_progress=progress_updates.append,
        )
        limited, _ = enricher.expand(
            seeds=[seed],
            direction="forward",
            limit_per_seed=1,
            source="openalex",
        )
    finally:
        enricher.close()

    assert warnings == []
    assert [item["title"] for item in candidates] == [
        "Citing One",
        "Citing Two",
        "Citing Three",
    ]
    assert len(limited) == 1
    assert limited[0]["title"] == "Citing One"
    assert any(
        item.get("stage") == "completed_direction" and item.get("fetched") == 3
        for item in progress_updates
    )


def test_auto_source_falls_back_to_opencitations_and_crossref() -> None:
    seed = {
        "paperId": "p-doi",
        "title": "DOI Seed",
        "doi": "10.1000/seed",
        "source": "Crossref",
        "rawPayload": {},
    }

    def handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if host == "api.openalex.org":
            return httpx.Response(429, json={"error": "budget"})
        if host == "api.semanticscholar.org":
            return httpx.Response(
                200,
                json={
                    "data": None,
                    "citingPaperInfo": {
                        "disclaimer": "The publisher elided references."
                    },
                },
            )
        if host == "opencitations.net":
            return httpx.Response(
                200,
                json=[
                    {
                        "citing": "10.1000/seed",
                        "cited": "10.1000/foundation",
                    }
                ],
            )
        if host == "api.crossref.org":
            return httpx.Response(
                200,
                json={
                    "message": {
                        "DOI": "10.1000/foundation",
                        "title": ["Crossref Foundation"],
                        "author": [{"given": "Grace", "family": "Hopper"}],
                        "published": {"date-parts": [[2020]]},
                        "is-referenced-by-count": 100,
                        "container-title": ["Journal of Tests"],
                    }
                },
            )
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    enricher = CitationEnricher(client=client)
    try:
        candidates, warnings = enricher.expand(
            seeds=[seed],
            direction="backward",
            limit_per_seed=5,
            source="auto",
        )
    finally:
        enricher.close()

    assert len(warnings) == 1
    assert "已回退至 OpenCitations/Crossref" in warnings[0]
    assert len(candidates) == 1
    assert candidates[0]["title"] == "Crossref Foundation"
    assert candidates[0]["sources"] == ["OpenCitations/Crossref"]
    assert candidates[0]["relationTypes"] == ["reference"]


def test_seed_identity_extraction() -> None:
    identities = extract_seed_identities(
        {
            "doi": "https://doi.org/10.1000/ABC",
            "rawPayload": {
                "id": "https://openalex.org/W12345678",
                "paperId": "a" * 40,
                "externalIds": {"ArXiv": "2401.12345"},
            },
        }
    )
    assert identities["doi"] == "10.1000/abc"
    assert identities["openalexId"] == "W12345678"
    assert identities["semanticScholarId"] == "a" * 40
    assert identities["arxivId"] == "2401.12345"


def test_matrix_response_requires_valid_chunk_evidence() -> None:
    chunks = [
        {
            "id": "chunk-1",
            "paper_id": "p1",
            "content": "We propose GraphRAG on the QA benchmark and improve F1 by 4 points.",
            "page_start": 3,
            "page_end": 3,
            "section": "Method",
            "subsection": "",
        },
        {
            "id": "chunk-2",
            "paper_id": "p1",
            "content": "A limitation is the high indexing cost.",
            "page_start": 8,
            "page_end": 8,
            "section": "Limitations",
            "subsection": "",
        },
    ]
    columns = [
        {"key": "method", "name": "核心方法", "description": ""},
        {"key": "limitations", "name": "主要局限", "description": ""},
    ]
    raw = json.dumps(
        {
            "cells": {
                "method": {
                    "value": "提出 GraphRAG",
                    "evidence": ["C1"],
                    "confidence": "high",
                    "note": "QA benchmark",
                },
                "limitations": {
                    "value": "成本高",
                    "evidence": ["C9"],
                    "confidence": "low",
                },
            }
        },
        ensure_ascii=False,
    )
    cells = parse_matrix_response(
        raw,
        columns=columns,
        chunks=chunks,
        paper_id="p1",
    )
    by_key = {item["columnKey"]: item for item in cells}
    assert by_key["method"]["status"] == "unverified"
    assert by_key["method"]["evidence"][0]["chunkId"] == "chunk-1"
    assert by_key["method"]["evidence"][0]["pageStart"] == 3
    assert by_key["limitations"]["status"] == "insufficient"
    assert by_key["limitations"]["value"] == ""
    assert by_key["limitations"]["evidence"] == []


def test_matrix_chunk_sampling_and_rule_fallback() -> None:
    chunks = [
        {
            "id": f"c{index}",
            "paper_id": "p1",
            "content": f"chunk {index}",
            "page_start": index + 1,
            "section": "Method" if index == 0 else "Other",
        }
        for index in range(10)
    ]
    selected = select_matrix_chunks(chunks, max_chunks=4)
    assert [item["id"] for item in selected] == ["c0", "c3", "c6", "c9"]

    fallback_chunks = [
        {
            "id": "m1",
            "paper_id": "p1",
            "content": "We propose a new method with a graph encoder.",
            "page_start": 2,
            "section": "Method",
        }
    ]
    cells = fallback_matrix_cells(
        columns=[{"key": "method", "name": "核心方法", "description": ""}],
        chunks=fallback_chunks,
        paper_id="p1",
    )
    assert cells[0]["status"] == "unverified"
    assert "graph encoder" in cells[0]["value"]
    assert cells[0]["evidence"][0]["pageStart"] == 2
