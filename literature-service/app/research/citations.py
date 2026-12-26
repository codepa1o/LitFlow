from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable
from urllib.parse import quote

import httpx

from ..dataset import clean_text, safe_int, safe_year
from ..ingestion.models import normalize_doi

OPENALEX_BASE = "https://api.openalex.org"
S2_BASE = "https://api.semanticscholar.org/graph/v1"
OCI_BASE = "https://opencitations.net/index/coci/api/v1"
CROSSREF_BASE = "https://api.crossref.org/works"

OPENALEX_ID_RE = re.compile(r"\b(W\d{3,})\b", re.I)
ARXIV_ID_RE = re.compile(r"(?:arxiv[:/.]|abs/)(\d{4}\.\d{4,5}(?:v\d+)?)", re.I)
ARXIV_BARE_ID_RE = re.compile(r"^(\d{4}\.\d{4,5}(?:v\d+)?)$", re.I)
S2_ID_RE = re.compile(r"^[0-9a-f]{40}$", re.I)
JATS_TAG_RE = re.compile(r"<[^>]+>")
OPENALEX_FIELDS = (
    "id,doi,display_name,title,abstract_inverted_index,publication_year,"
    "cited_by_count,authorships,keywords,concepts,primary_location,"
    "best_oa_location,referenced_works"
)
S2_PAPER_FIELDS = (
    "paperId,title,abstract,authors,year,citationCount,url,venue,"
    "externalIds,openAccessPdf,fieldsOfStudy"
)
OCI_FALLBACK_FIELDS = (
    "contexts,intents,isInfluential,"
    "citedPaper.paperId,citedPaper.title,citedPaper.abstract,"
    "citedPaper.authors,citedPaper.year,citedPaper.citationCount,"
    "citedPaper.url,citedPaper.venue,citedPaper.externalIds,"
    "citedPaper.openAccessPdf,citedPaper.fieldsOfStudy"
)


class CitationSourceError(RuntimeError):
    """上游引文数据源不可用或返回了无法解析的数据。"""


def _safe_url(value: Any) -> str:
    url = clean_text(value)
    return url if url.lower().startswith(("http://", "https://")) else ""


def _identity_values(seed: dict[str, Any]) -> list[str]:
    raw = seed.get("rawPayload") or seed.get("raw_payload") or {}
    values: list[str] = []
    for source in (seed, raw):
        if not isinstance(source, dict):
            continue
        for key in ("source_id", "sourceId", "id", "paperId", "url", "doi"):
            value = source.get(key)
            if isinstance(value, (str, int)):
                values.append(str(value))
        external = source.get("externalIds") or source.get("external_ids")
        if isinstance(external, dict):
            values.extend(str(value) for value in external.values() if value)
    return values


def extract_seed_identities(seed: dict[str, Any]) -> dict[str, str]:
    values = _identity_values(seed)
    doi = normalize_doi(seed.get("doi") or (seed.get("rawPayload") or {}).get("doi"))
    openalex_id = ""
    s2_id = ""
    arxiv_id = ""
    for value in values:
        if not openalex_id:
            match = OPENALEX_ID_RE.search(value)
            if match:
                openalex_id = match.group(1).upper()
        if not s2_id and S2_ID_RE.match(value.strip()):
            s2_id = value.strip()
        if not arxiv_id:
            match = ARXIV_ID_RE.search(value)
            if match:
                arxiv_id = match.group(1)
            else:
                match = ARXIV_BARE_ID_RE.match(value.strip())
                if match:
                    arxiv_id = match.group(1)
    return {
        "doi": doi,
        "openalexId": openalex_id,
        "semanticScholarId": s2_id,
        "arxivId": arxiv_id,
    }


def _openalex_abstract(value: Any) -> str:
    if not isinstance(value, dict):
        return ""
    positioned: list[tuple[int, str]] = []
    for word, positions in value.items():
        if not isinstance(positions, list):
            continue
        for position in positions:
            if isinstance(position, int):
                positioned.append((position, str(word)))
    positioned.sort(key=lambda item: item[0])
    return clean_text(" ".join(word for _, word in positioned))


def normalize_openalex_work(work: dict[str, Any]) -> dict[str, Any]:
    title = clean_text(work.get("display_name") or work.get("title"))
    if not title:
        return {}
    authorships = work.get("authorships") or []
    authors: list[str] = []
    affiliations: list[str] = []
    for item in authorships:
        if not isinstance(item, dict):
            continue
        name = clean_text((item.get("author") or {}).get("display_name"))
        if name and name not in authors:
            authors.append(name)
        for institution in item.get("institutions") or []:
            if not isinstance(institution, dict):
                continue
            affiliation = clean_text(institution.get("display_name"))
            if affiliation and affiliation not in affiliations:
                affiliations.append(affiliation)
    keywords = []
    for item in (work.get("keywords") or work.get("concepts") or []):
        if not isinstance(item, dict):
            continue
        keyword = clean_text(item.get("display_name") or item.get("keyword"))
        if keyword and keyword not in keywords:
            keywords.append(keyword)
    location = work.get("primary_location") or {}
    source = location.get("source") or {}
    oa_location = work.get("best_oa_location") or {}
    openalex_url = clean_text(work.get("id"))
    return {
        "title": title,
        "abstract": _openalex_abstract(work.get("abstract_inverted_index")),
        "authors": authors,
        "citations": max(0, safe_int(work.get("cited_by_count"), 0) or 0),
        "source": "OpenAlex",
        "url": _safe_url(location.get("landing_page_url")) or openalex_url,
        "pdf_url": _safe_url(oa_location.get("pdf_url"))
        or _safe_url(location.get("pdf_url")),
        "source_id": openalex_url,
        "year": safe_year(work.get("publication_year")),
        "keywords": keywords,
        "venue": clean_text(source.get("display_name")),
        "affiliation": "; ".join(affiliations),
        "doi": normalize_doi(work.get("doi")),
        "referenced_works": [
            clean_text(item)
            for item in (work.get("referenced_works") or [])
            if clean_text(item)
        ],
    }


def normalize_s2_paper(paper: dict[str, Any]) -> dict[str, Any]:
    title = clean_text(paper.get("title"))
    if not title:
        return {}
    external = paper.get("externalIds") or {}
    open_access = paper.get("openAccessPdf") or {}
    return {
        "title": title,
        "abstract": clean_text(paper.get("abstract")),
        "authors": [
            clean_text(item.get("name"))
            for item in (paper.get("authors") or [])
            if isinstance(item, dict) and clean_text(item.get("name"))
        ],
        "citations": max(0, safe_int(paper.get("citationCount"), 0) or 0),
        "source": "Semantic Scholar",
        "url": _safe_url(paper.get("url")),
        "pdf_url": _safe_url(open_access.get("url")),
        "source_id": clean_text(paper.get("paperId")),
        "year": safe_year(paper.get("year")),
        "keywords": [
            clean_text(item)
            for item in (paper.get("fieldsOfStudy") or [])
            if clean_text(item)
        ],
        "venue": clean_text(paper.get("venue")),
        "affiliation": "",
        "doi": normalize_doi(external.get("DOI")),
        "arxiv_id": clean_text(external.get("ArXiv")),
    }


def normalize_crossref_work(message: dict[str, Any], doi: str = "") -> dict[str, Any]:
    titles = message.get("title") or []
    title = clean_text(titles[0] if isinstance(titles, list) and titles else titles)
    if not title:
        return {}
    authors: list[str] = []
    for item in message.get("author") or []:
        if not isinstance(item, dict):
            continue
        name = clean_text(
            " ".join(
                part
                for part in (item.get("given"), item.get("family"))
                if clean_text(part)
            )
            or item.get("name")
        )
        if name and name not in authors:
            authors.append(name)
    published = message.get("published") or message.get("issued") or {}
    parts = published.get("date-parts") if isinstance(published, dict) else None
    year = None
    if isinstance(parts, list) and parts and isinstance(parts[0], list) and parts[0]:
        year = safe_year(parts[0][0])
    containers = message.get("container-title") or []
    venue = clean_text(
        containers[0] if isinstance(containers, list) and containers else containers
    )
    abstract = clean_text(JATS_TAG_RE.sub(" ", clean_text(message.get("abstract"))))
    resources = message.get("link") or []
    pdf_url = ""
    for resource in resources:
        if not isinstance(resource, dict):
            continue
        candidate = _safe_url(resource.get("URL"))
        content_type = clean_text(resource.get("content-type")).lower()
        if candidate and ("pdf" in content_type or candidate.lower().endswith(".pdf")):
            pdf_url = candidate
            break
    normalized_doi = normalize_doi(message.get("DOI") or doi)
    return {
        "title": title,
        "abstract": abstract,
        "authors": authors,
        "citations": max(0, safe_int(message.get("is-referenced-by-count"), 0) or 0),
        "source": "OpenCitations/Crossref",
        "url": (
            f"https://doi.org/{normalized_doi}"
            if normalized_doi
            else _safe_url(message.get("URL"))
        ),
        "pdf_url": pdf_url,
        "source_id": normalized_doi,
        "year": year,
        "keywords": message.get("subject") or [],
        "venue": venue,
        "affiliation": "",
        "doi": normalized_doi,
    }


def _candidate_key(record: dict[str, Any], identities: dict[str, str]) -> str:
    if record.get("doi"):
        return "doi:" + str(record["doi"]).lower()
    openalex_id = identities.get("openalexId", "")
    if openalex_id:
        return "openalex:" + openalex_id
    s2_id = identities.get("semanticScholarId", "")
    if s2_id:
        return "s2:" + s2_id
    title = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", str(record.get("title") or "").lower())
    return f"title:{title}|{record.get('year') or ''}"


def _record_identities(record: dict[str, Any]) -> dict[str, str]:
    doi = normalize_doi(record.get("doi"))
    source_id = clean_text(record.get("source_id"))
    openalex_id = ""
    s2_id = ""
    match = OPENALEX_ID_RE.search(source_id)
    if match:
        openalex_id = match.group(1).upper()
    if S2_ID_RE.match(source_id):
        s2_id = source_id
    return {
        "doi": doi,
        "openalexId": openalex_id,
        "semanticScholarId": s2_id,
        "arxivId": clean_text(record.get("arxiv_id")),
    }


@dataclass
class _Accumulator:
    record: dict[str, Any]
    relations: set[str] = field(default_factory=set)
    seed_paper_ids: set[str] = field(default_factory=set)
    seed_titles: set[str] = field(default_factory=set)
    sources: set[str] = field(default_factory=set)
    paths: list[dict[str, str]] = field(default_factory=list)

    def add(
        self,
        relation: str,
        seed: dict[str, Any],
        source: str,
    ) -> None:
        self.relations.add(relation)
        self.seed_paper_ids.add(str(seed.get("paperId") or seed.get("id") or ""))
        self.seed_titles.add(str(seed.get("title") or ""))
        self.sources.add(source)
        path = {
            "direction": relation,
            "seedPaperId": str(seed.get("paperId") or seed.get("id") or ""),
            "seedTitle": str(seed.get("title") or ""),
            "source": source,
        }
        if path not in self.paths and len(self.paths) < 12:
            self.paths.append(path)


class CitationEnricher:
    """Use OpenAlex, Semantic Scholar and OpenCitations as interchangeable providers."""

    def __init__(
        self,
        *,
        client: httpx.Client | None = None,
        timeout_seconds: float = 12.0,
    ) -> None:
        self._owns_client = client is None
        self.client = client or httpx.Client(
            timeout=httpx.Timeout(timeout_seconds, connect=5.0),
            follow_redirects=True,
        )
        self.openalex_api_key = clean_text(os.getenv("OPENALEX_API_KEY"))
        self.openalex_email = clean_text(os.getenv("OPENALEX_EMAIL"))
        self.s2_api_key = clean_text(
            os.getenv("SEMANTIC_SCHOLAR_API_KEY") or os.getenv("S2_API_KEY")
        )

    def close(self) -> None:
        if self._owns_client:
            self.client.close()

    def _get_json(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        provider: str,
    ) -> Any:
        try:
            response = self.client.get(url, params=params, headers=headers)
        except httpx.HTTPError as exc:
            raise CitationSourceError(f"{provider} network error: {exc}") from exc
        if response.status_code < 200 or response.status_code >= 300:
            raise CitationSourceError(
                f"{provider} HTTP {response.status_code}"
            )
        try:
            return response.json()
        except ValueError as exc:
            raise CitationSourceError(f"{provider} returned invalid JSON") from exc

    def _openalex_headers(self) -> dict[str, str]:
        if self.openalex_api_key:
            return {"Authorization": f"Bearer {self.openalex_api_key}"}
        return {}

    def _openalex_params(self, **params: Any) -> dict[str, Any]:
        result = {key: value for key, value in params.items() if value is not None}
        if self.openalex_email:
            result["mailto"] = self.openalex_email
        return result

    def _openalex_resolve(self, seed: dict[str, Any], identities: dict[str, str]) -> dict[str, Any]:
        headers = self._openalex_headers()
        openalex_id = identities.get("openalexId")
        doi = identities.get("doi")
        if openalex_id:
            payload = self._get_json(
                f"{OPENALEX_BASE}/works/{openalex_id}",
                params=self._openalex_params(select=OPENALEX_FIELDS),
                headers=headers,
                provider="OpenAlex",
            )
            return payload if isinstance(payload, dict) else {}
        if doi:
            doi_path = quote(f"https://doi.org/{doi}", safe=":/")
            payload = self._get_json(
                f"{OPENALEX_BASE}/works/{doi_path}",
                params=self._openalex_params(select=OPENALEX_FIELDS),
                headers=headers,
                provider="OpenAlex",
            )
            return payload if isinstance(payload, dict) else {}
        title = clean_text(seed.get("title"))
        if not title:
            return {}
        payload = self._get_json(
            f"{OPENALEX_BASE}/works",
            params=self._openalex_params(
                search=title,
                **{"per-page": 5},
                select=OPENALEX_FIELDS,
            ),
            headers=headers,
            provider="OpenAlex",
        )
        target = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", title.lower())
        for work in payload.get("results") or []:
            candidate = re.sub(
                r"[^a-z0-9\u4e00-\u9fff]+",
                "",
                clean_text(work.get("display_name") or work.get("title")).lower(),
            )
            if candidate == target:
                return work
        return {}

    def _openalex_expand(
        self,
        seed: dict[str, Any],
        identities: dict[str, str],
        direction: str,
        limit: int | None,
        year_from: int | None,
        year_to: int | None,
        on_progress: Callable[[dict[str, Any]], None] | None = None,
    ) -> tuple[list[dict[str, Any]], str]:
        work = self._openalex_resolve(seed, identities)
        if not work:
            return [], ""
        work_id = clean_text(work.get("id")).rstrip("/").split("/")[-1]
        headers = self._openalex_headers()
        if direction == "backward":
            reference_ids = [
                clean_text(item).rstrip("/").split("/")[-1]
                for item in (work.get("referenced_works") or [])
                if clean_text(item)
            ]
            reference_ids = [item for item in reference_ids if item and item != work_id]
            works: list[dict[str, Any]] = []
            for offset in range(0, len(reference_ids), 50):
                batch = reference_ids[offset : offset + 50]
                payload = self._get_json(
                    f"{OPENALEX_BASE}/works",
                    params=self._openalex_params(
                        filter="openalex_id:" + "|".join(batch),
                        **{"per-page": 50},
                        select=OPENALEX_FIELDS,
                    ),
                    headers=headers,
                    provider="OpenAlex",
                )
                works.extend(
                    item for item in (payload.get("results") or []) if isinstance(item, dict)
                )
                if on_progress:
                    on_progress(
                        {
                            "stage": "fetching_references",
                            "pages": offset // 50 + 1,
                            "fetched": len(works),
                            "total": len(reference_ids),
                        }
                    )
            records = [normalize_openalex_work(item) for item in works]
        else:
            if not work_id:
                return [], ""
            records = []
            cursor = "*"
            page = 0
            total_hint: int | None = None
            eligible_count = 0
            while cursor:
                payload = self._get_json(
                    f"{OPENALEX_BASE}/works",
                    params=self._openalex_params(
                        filter=f"cites:{work_id}",
                        sort="cited_by_count:desc",
                        cursor=cursor,
                        **{"per-page": 50},
                        select=OPENALEX_FIELDS,
                    ),
                    headers=headers,
                    provider="OpenAlex",
                )
                page += 1
                results = [
                    item for item in (payload.get("results") or []) if isinstance(item, dict)
                ]
                for item in results:
                    record = normalize_openalex_work(item)
                    if not record:
                        continue
                    records.append(record)
                    if (
                        year_from is not None
                        and record.get("year") is not None
                        and record["year"] < year_from
                    ):
                        continue
                    if (
                        year_to is not None
                        and record.get("year") is not None
                        and record["year"] > year_to
                    ):
                        continue
                    eligible_count += 1
                meta = payload.get("meta") or {}
                if isinstance(meta.get("count"), int):
                    total_hint = meta["count"]
                if on_progress:
                    on_progress(
                        {
                            "stage": "fetching_citations",
                            "pages": page,
                            "fetched": len(records),
                            "total": total_hint,
                        }
                    )
                next_cursor = clean_text(meta.get("next_cursor"))
                if (
                    not results
                    or not next_cursor
                    or (limit is not None and eligible_count >= limit)
                ):
                    break
                cursor = next_cursor
        filtered = [
            record
            for record in records
            if record
            and (year_from is None or record.get("year") is None or record["year"] >= year_from)
            and (year_to is None or record.get("year") is None or record["year"] <= year_to)
        ]
        filtered.sort(
            key=lambda item: (-(item.get("citations") or 0), -(item.get("year") or 0))
        )
        return filtered if limit is None else filtered[:limit], clean_text(work.get("id"))

    def _s2_headers(self) -> dict[str, str]:
        return {"x-api-key": self.s2_api_key} if self.s2_api_key else {}

    def _s2_resolve_id(
        self,
        seed: dict[str, Any],
        identities: dict[str, str],
    ) -> str:
        if identities.get("semanticScholarId"):
            return identities["semanticScholarId"]
        if identities.get("doi"):
            return "DOI:" + identities["doi"]
        if identities.get("arxivId"):
            return "ARXIV:" + identities["arxivId"]
        title = clean_text(seed.get("title"))
        if not title:
            return ""
        payload = self._get_json(
            f"{S2_BASE}/paper/search",
            params={"query": title, "limit": 5, "fields": S2_PAPER_FIELDS},
            headers=self._s2_headers(),
            provider="Semantic Scholar",
        )
        target = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", title.lower())
        for paper in payload.get("data") or []:
            candidate = re.sub(
                r"[^a-z0-9\u4e00-\u9fff]+",
                "",
                clean_text(paper.get("title")).lower(),
            )
            if candidate == target:
                return clean_text(paper.get("paperId"))
        return ""

    def _s2_expand(
        self,
        seed: dict[str, Any],
        identities: dict[str, str],
        direction: str,
        limit: int | None,
        year_from: int | None,
        year_to: int | None,
        on_progress: Callable[[dict[str, Any]], None] | None = None,
    ) -> tuple[list[dict[str, Any]], str]:
        paper_id = self._s2_resolve_id(seed, identities)
        if not paper_id:
            return [], ""
        endpoint = "references" if direction == "backward" else "citations"
        fields = S2_PAPER_FIELDS
        if direction == "backward":
            fields = "contexts,intents,isInfluential,citedPaper." + S2_PAPER_FIELDS.replace(
                ",", ",citedPaper."
            )
            nested_key = "citedPaper"
        else:
            fields = "contexts,intents,isInfluential,citingPaper." + S2_PAPER_FIELDS.replace(
                ",", ",citingPaper."
            )
            nested_key = "citingPaper"
        records: list[dict[str, Any]] = []
        offset = 0
        page = 0
        page_size = 100
        while True:
            payload = self._get_json(
                f"{S2_BASE}/paper/{quote(paper_id, safe=':')}/{endpoint}",
                params={
                    "fields": fields,
                    "limit": page_size,
                    "offset": offset,
                },
                headers=self._s2_headers(),
                provider="Semantic Scholar",
            )
            if payload.get("data") is None:
                info = payload.get("citingPaperInfo") or {}
                notice = clean_text(info.get("disclaimer"))
                raise CitationSourceError(
                    "Semantic Scholar 的引用列表被出版商隐藏或尚未收录"
                    + (f"：{notice[:120]}" if notice else "")
                )
            page += 1
            items = payload.get("data") or []
            for item in items:
                paper = item.get(nested_key) if isinstance(item, dict) else None
                if not isinstance(paper, dict):
                    continue
                record = normalize_s2_paper(paper)
                if not record:
                    continue
                if (
                    year_from is not None
                    and record.get("year") is not None
                    and record["year"] < year_from
                ):
                    continue
                if (
                    year_to is not None
                    and record.get("year") is not None
                    and record["year"] > year_to
                ):
                    continue
                records.append(record)
            if on_progress:
                on_progress(
                    {
                        "stage": "fetching_citations"
                        if direction == "forward"
                        else "fetching_references",
                        "pages": page,
                        "fetched": len(records),
                    }
                )
            if len(items) < page_size:
                break
            if limit is not None and len(records) >= limit:
                break
            next_offset = payload.get("next")
            if isinstance(next_offset, int) and next_offset > offset:
                offset = next_offset
            else:
                offset += page_size
        filtered = records
        filtered.sort(
            key=lambda item: (-(item.get("citations") or 0), -(item.get("year") or 0))
        )
        return filtered if limit is None else filtered[:limit], paper_id

    def _opencitations_expand(
        self,
        seed: dict[str, Any],
        identities: dict[str, str],
        direction: str,
        limit: int | None,
        year_from: int | None,
        year_to: int | None,
        on_progress: Callable[[dict[str, Any]], None] | None = None,
    ) -> tuple[list[dict[str, Any]], str]:
        doi = identities.get("doi")
        if not doi or direction != "backward":
            return [], ""
        payload = self._get_json(
            f"{OCI_BASE}/references/{quote(doi, safe='')}",
            provider="OpenCitations",
        )
        referenced_dois: list[str] = []
        for item in payload if isinstance(payload, list) else []:
            if not isinstance(item, dict):
                continue
            cited = normalize_doi(item.get("cited"))
            if cited and cited != doi and cited not in referenced_dois:
                referenced_dois.append(cited)
        records: list[dict[str, Any]] = []
        metadata_errors: list[str] = []
        consecutive_errors = 0
        for index, referenced_doi in enumerate(referenced_dois, start=1):
            if limit is not None and len(records) >= limit:
                break
            try:
                message = self._get_json(
                    f"{CROSSREF_BASE}/{quote(referenced_doi, safe='')}",
                    provider="Crossref",
                )
            except CitationSourceError as exc:
                metadata_errors.append(str(exc))
                consecutive_errors += 1
                if not records and consecutive_errors >= 3:
                    raise CitationSourceError(metadata_errors[-1]) from exc
                continue
            consecutive_errors = 0
            record = normalize_crossref_work(
                message.get("message") or {},
                referenced_doi,
            )
            if not record:
                continue
            if year_from is not None and record.get("year") is not None and record["year"] < year_from:
                continue
            if year_to is not None and record.get("year") is not None and record["year"] > year_to:
                continue
            records.append(record)
            if on_progress:
                on_progress(
                    {
                        "stage": "fetching_reference_metadata",
                        "pages": index,
                        "fetched": len(records),
                        "total": len(referenced_dois),
                    }
                )
        records.sort(
            key=lambda item: (-(item.get("citations") or 0), -(item.get("year") or 0))
        )
        if not records and metadata_errors:
            raise CitationSourceError(metadata_errors[-1])
        return records if limit is None else records[:limit], "DOI:" + doi

    def _adapters_for_seed(
        self,
        seed: dict[str, Any],
        identities: dict[str, str],
        requested_source: str,
    ) -> list[tuple[str, Any]]:
        adapters = {
            "openalex": self._openalex_expand,
            "semantic_scholar": self._s2_expand,
            "opencitations": self._opencitations_expand,
        }
        if requested_source != "auto":
            return [(requested_source, adapters[requested_source])]
        order: list[str] = []
        source = clean_text(seed.get("source")).lower()
        if identities.get("openalexId") or "openalex" in source:
            order.append("openalex")
        if identities.get("semanticScholarId") or "semantic" in source:
            order.append("semantic_scholar")
        for name in ("openalex", "semantic_scholar", "opencitations"):
            if name not in order:
                order.append(name)
        return [(name, adapters[name]) for name in order]

    def expand(
        self,
        *,
        seeds: list[dict[str, Any]],
        direction: str,
        limit_per_seed: int | None,
        year_from: int | None = None,
        year_to: int | None = None,
        source: str = "auto",
        on_progress: Callable[[dict[str, Any]], None] | None = None,
    ) -> tuple[list[dict[str, Any]], list[str]]:
        accumulators: dict[str, _Accumulator] = {}
        warnings: list[str] = []
        directions = (
            ["backward", "forward"]
            if direction == "both"
            else [direction]
        )
        direction_labels = {
            "backward": "参考文献",
            "forward": "施引文献",
        }
        total_directions = len(seeds) * len(directions)
        completed_directions = 0
        for seed_index, seed in enumerate(seeds, start=1):
            identities = extract_seed_identities(seed)
            seed_label = str(seed.get("title") or seed.get("paperId") or "未命名种子")
            for direction_index, selected_direction in enumerate(directions, start=1):
                base_progress = {
                    "seedIndex": seed_index,
                    "seedTotal": len(seeds),
                    "seedTitle": seed_label,
                    "direction": selected_direction,
                    "directionLabel": direction_labels[selected_direction],
                    "directionIndex": direction_index,
                    "directionTotal": len(directions),
                    "completedDirections": completed_directions,
                    "totalDirections": total_directions,
                }
                last_progress_at = [0.0]
                last_progress_stage = [""]

                def report(
                    update: dict[str, Any],
                    *,
                    force: bool = False,
                ) -> None:
                    if on_progress is None:
                        return
                    now = time.monotonic()
                    stage = str(update.get("stage") or "")
                    if (
                        not force
                        and stage == last_progress_stage[0]
                        and now - last_progress_at[0] < 0.8
                    ):
                        return
                    last_progress_at[0] = now
                    last_progress_stage[0] = stage
                    on_progress({**base_progress, **update})

                report({"stage": "resolving", "fetched": 0}, force=True)
                errors: list[str] = []
                adapter_records: list[dict[str, Any]] = []
                used_source = ""
                for name, adapter in self._adapters_for_seed(
                    seed,
                    identities,
                    source,
                ):
                    if name == "opencitations" and selected_direction == "forward":
                        continue
                    try:
                        records, _resolved_id = adapter(
                            seed,
                            identities,
                            selected_direction,
                            limit_per_seed,
                            year_from,
                            year_to,
                            on_progress=report,
                        )
                    except (CitationSourceError, OSError) as exc:
                        errors.append(str(exc))
                        continue
                    adapter_records = records
                    used_source = {
                        "openalex": "OpenAlex",
                        "semantic_scholar": "Semantic Scholar",
                        "opencitations": "OpenCitations/Crossref",
                    }[name]
                    break
                if not used_source:
                    detail = "；".join(errors) if errors else "数据源未返回可识别的种子论文"
                    warnings.append(
                        f"《{seed_label[:80]}》{direction_labels[selected_direction]}：{detail}"
                    )
                    completed_directions += 1
                    report(
                        {
                            "stage": "failed_direction",
                            "fetched": 0,
                            "error": detail,
                            "completedDirections": completed_directions,
                        },
                        force=True,
                    )
                    continue
                if errors:
                    warnings.append(
                        f"《{seed_label[:80]}》{direction_labels[selected_direction]}："
                        f"前序来源不可用（{'；'.join(errors)}），已回退至 {used_source} "
                        f"并获取 {len(adapter_records)} 条。"
                    )
                relation = "reference" if selected_direction == "backward" else "citing"
                for record in adapter_records:
                    record_identities = _record_identities(record)
                    key = _candidate_key(record, record_identities)
                    if not key or key in {"title:|", "title:|None"}:
                        continue
                    accumulator = accumulators.get(key)
                    if accumulator is None:
                        accumulator = _Accumulator(record=dict(record))
                        accumulators[key] = accumulator
                    else:
                        for field_name, value in record.items():
                            if value and not accumulator.record.get(field_name):
                                accumulator.record[field_name] = value
                        if (record.get("citations") or 0) > (
                            accumulator.record.get("citations") or 0
                        ):
                            accumulator.record["citations"] = record.get("citations")
                    accumulator.add(relation, seed, used_source)
                completed_directions += 1
                report(
                    {
                        "stage": "completed_direction",
                        "source": used_source,
                        "fetched": len(adapter_records),
                        "completedDirections": completed_directions,
                    },
                    force=True,
                )
        candidates: list[dict[str, Any]] = []
        for key, accumulator in accumulators.items():
            record = accumulator.record
            identities = _record_identities(record)
            candidates.append(
                {
                    "candidateKey": key,
                    "title": record.get("title") or "",
                    "year": record.get("year"),
                    "doi": record.get("doi") or "",
                    "citations": int(record.get("citations") or 0),
                    "venue": record.get("venue") or "",
                    "record": record,
                    "relationTypes": sorted(accumulator.relations),
                    "seedPaperIds": sorted(item for item in accumulator.seed_paper_ids if item),
                    "seedTitles": sorted(item for item in accumulator.seed_titles if item),
                    "paths": accumulator.paths,
                    "sources": sorted(accumulator.sources),
                }
            )
        candidates.sort(
            key=lambda item: (
                -len(item["relationTypes"]),
                -(item.get("citations") or 0),
                -(item.get("year") or 0),
                str(item.get("title") or "").lower(),
            )
        )
        return candidates, warnings[:50]
