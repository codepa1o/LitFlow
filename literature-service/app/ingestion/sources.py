from __future__ import annotations

import os
import html
import re
import xml.etree.ElementTree as ET
from typing import Any

import httpx

from ..dataset import clean_text, safe_int
from .http import RetryHttpClient
from .models import normalize_doi

ATOM = "{http://www.w3.org/2005/Atom}"
ARXIV = "{http://arxiv.org/schemas/atom}"
_JATS_TAG = re.compile(r"<[^>]+>")


def _strip_markup(value: Any) -> str:
    return clean_text(html.unescape(_JATS_TAG.sub(" ", str(value or ""))))


def _safe_http_url(value: Any) -> str:
    url = clean_text(value)
    return url if url.startswith(("http://", "https://")) else ""


def _reconstruct_openalex_abstract(inverted: dict[str, list[int]] | None) -> str:
    if not inverted:
        return ""
    positions: dict[int, str] = {}
    max_position = -1
    for word, indexes in inverted.items():
        for index in indexes or []:
            positions[int(index)] = word
            max_position = max(max_position, int(index))
    return " ".join(positions.get(index, "") for index in range(max_position + 1)).strip()


def _openalex_affiliation(authorship: dict[str, Any]) -> str:
    raw = authorship.get("raw_affiliation_strings") or []
    if raw:
        return "; ".join(clean_text(item) for item in raw if clean_text(item))
    institutions = []
    for institution in authorship.get("institutions") or []:
        name = clean_text(institution.get("display_name"))
        if name:
            institutions.append(name)
    return "; ".join(dict.fromkeys(institutions))


class SourceAdapter:
    name = "unknown"
    sleep_seconds = 1.0

    def fetch(
        self,
        http: RetryHttpClient,
        query: str,
        limit: int,
        offset: int = 0,
        *,
        from_year: int | None = None,
        to_year: int | None = None,
    ) -> list[dict[str, Any]]:
        raise NotImplementedError


class ArxivSource(SourceAdapter):
    name = "arxiv"
    sleep_seconds = 3.0
    endpoint = "https://export.arxiv.org/api/query"

    def fetch(
        self,
        http: RetryHttpClient,
        query: str,
        limit: int,
        offset: int = 0,
        *,
        from_year: int | None = None,
        to_year: int | None = None,
    ) -> list[dict[str, Any]]:
        search_query = f'all:"{query}"'
        if from_year or to_year:
            start = f"{from_year or 1900}01010000"
            end = f"{to_year or 2100}12312359"
            search_query = f"{search_query} AND submittedDate:[{start} TO {end}]"
        try:
            response = http.get(
                self.endpoint,
                params={
                    "search_query": search_query,
                    "start": max(0, offset),
                    "max_results": max(1, min(limit, 100)),
                    "sortBy": "submittedDate",
                    "sortOrder": "descending",
                },
            )
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 429:
                raise RuntimeError(
                    "arXiv rate limited the request (HTTP 429); retry later"
                ) from exc
            raise
        root = ET.fromstring(response.text)
        items: list[dict[str, Any]] = []
        for entry in root.findall(f"{ATOM}entry"):
            title = clean_text(" ".join((entry.findtext(f"{ATOM}title") or "").split()))
            if not title:
                continue
            summary = clean_text(" ".join((entry.findtext(f"{ATOM}summary") or "").split()))
            authors = [
                clean_text(author.findtext(f"{ATOM}name") or "")
                for author in entry.findall(f"{ATOM}author")
            ]
            published = clean_text(entry.findtext(f"{ATOM}published") or "")
            url = clean_text(entry.findtext(f"{ATOM}id") or "")
            categories = [
                clean_text(category.attrib.get("term") or "")
                for category in entry.findall(f"{ATOM}category")
            ]
            doi = clean_text(entry.findtext(f"{ARXIV}doi") or "")
            url = _safe_http_url(url)
            arxiv_id = url.rsplit("/abs/", 1)[-1] if "/abs/" in url else ""
            pdf_url = f"https://arxiv.org/pdf/{arxiv_id}.pdf" if arxiv_id else ""
            items.append(
                {
                    "title": title,
                    "abstract": summary,
                    "authors": [author for author in authors if author],
                    "citations": None,
                    "citations_known": False,
                    "source": "arXiv",
                    "url": url,
                    "pdf_url": _safe_http_url(pdf_url),
                    "source_id": arxiv_id,
                    "arxiv_id": arxiv_id,
                    "year": safe_int(published[:4]),
                    "keywords": [item for item in categories if item],
                    "venue": "arXiv",
                    "affiliation": "",
                    "doi": normalize_doi(doi),
                }
            )
        return items


class OpenAlexSource(SourceAdapter):
    name = "openalex"
    sleep_seconds = 1.0
    endpoint = "https://api.openalex.org/works"

    def fetch(
        self,
        http: RetryHttpClient,
        query: str,
        limit: int,
        offset: int = 0,
        *,
        from_year: int | None = None,
        to_year: int | None = None,
    ) -> list[dict[str, Any]]:
        page_size = max(1, min(limit, 200))
        filters: list[str] = []
        if from_year is not None:
            filters.append(f"from_publication_date:{from_year}-01-01")
        if to_year is not None:
            filters.append(f"to_publication_date:{to_year}-12-31")
        params: dict[str, Any] = {
            "search": query,
            "per-page": page_size,
            "page": max(1, offset // page_size + 1),
            "sort": "relevance_score:desc",
        }
        if filters:
            params["filter"] = ",".join(filters)
        api_key = clean_text(os.getenv("OPENALEX_API_KEY"))
        email = clean_text(os.getenv("OPENALEX_EMAIL"))
        headers: dict[str, str] | None = None
        if api_key or email:
            headers = {}
            if api_key:
                headers["Authorization"] = f"Bearer {api_key}"
            if email:
                headers["User-Agent"] = f"LitFlow/1.0 (mailto:{email})"
        response = http.get(
            self.endpoint,
            params=params,
            headers=headers,
        )
        payload = response.json()
        items: list[dict[str, Any]] = []
        for work in payload.get("results") or []:
            title = clean_text(work.get("display_name") or work.get("title"))
            if not title:
                continue
            authorship_rows = work.get("authorships") or []
            authors = [
                clean_text((row.get("author") or {}).get("display_name"))
                for row in authorship_rows
            ]
            affiliations = [
                name
                for name in (_openalex_affiliation(row) for row in authorship_rows)
                if name
            ]
            keywords: list[str] = []
            for concept in work.get("keywords") or work.get("concepts") or []:
                label = clean_text(concept.get("display_name") or concept.get("keyword"))
                if label and label not in keywords:
                    keywords.append(label)
            location = work.get("primary_location") or {}
            source_info = location.get("source") or {}
            best_oa_location = work.get("best_oa_location") or {}
            pdf_url = clean_text(best_oa_location.get("pdf_url")) or clean_text(
                location.get("pdf_url")
            )
            cited_by_count = work.get("cited_by_count")
            items.append(
                {
                    "title": title,
                    "abstract": clean_text(_reconstruct_openalex_abstract(work.get("abstract_inverted_index"))),
                    "authors": [author for author in authors if author],
                    "citations": max(0, safe_int(cited_by_count, 0) or 0),
                    "citations_known": cited_by_count is not None,
                    "source": "OpenAlex",
                    "url": clean_text(location.get("landing_page_url") or work.get("id")),
                    "pdf_url": _safe_http_url(pdf_url),
                    "source_id": clean_text(work.get("id")),
                    "year": safe_int(work.get("publication_year")),
                    "keywords": keywords,
                    "venue": clean_text(source_info.get("display_name")),
                    "affiliation": "; ".join(dict.fromkeys(affiliations)),
                    "doi": normalize_doi(work.get("doi")),
                }
            )
        return items


class CrossrefSource(SourceAdapter):
    name = "crossref"
    sleep_seconds = 1.0
    endpoint = "https://api.crossref.org/works"

    def fetch(
        self,
        http: RetryHttpClient,
        query: str,
        limit: int,
        offset: int = 0,
        *,
        from_year: int | None = None,
        to_year: int | None = None,
    ) -> list[dict[str, Any]]:
        response = http.get(
            self.endpoint,
            params={
                "query": query,
                "rows": max(1, min(limit, 100)),
                "offset": max(0, offset),
                "select": "DOI,title,author,abstract,published,issued,subject,URL,type,container-title,is-referenced-by-count",
            },
        )
        payload = response.json().get("message") or {}
        items: list[dict[str, Any]] = []
        for work in payload.get("items") or []:
            title = clean_text((work.get("title") or [""])[0])
            if not title:
                continue
            date_parts = (
                (work.get("issued") or {}).get("date-parts")
                or (work.get("published") or {}).get("date-parts")
                or []
            )
            year = None
            if date_parts and date_parts[0]:
                year = safe_int(date_parts[0][0])
            authors: list[str] = []
            affiliations: list[str] = []
            for author in work.get("author") or []:
                name = clean_text(
                    f"{author.get('given', '')} {author.get('family', '')}".strip()
                )
                if name:
                    authors.append(name)
                for affiliation in author.get("affiliation") or []:
                    org = clean_text(affiliation.get("name"))
                    if org and org not in affiliations:
                        affiliations.append(org)
            doi = normalize_doi(work.get("DOI"))
            items.append(
                {
                    "title": title,
                    "abstract": _strip_markup(work.get("abstract")),
                    "authors": authors,
                    "citations": max(
                        0, safe_int(work.get("is-referenced-by-count"), 0) or 0
                    ),
                    "source": "CrossRef",
                    "url": clean_text(work.get("URL")) or (f"https://doi.org/{doi}" if doi else ""),
                    "year": year,
                    "keywords": [
                        clean_text(item)
                        for item in (work.get("subject") or [])
                        if clean_text(item)
                    ],
                    "venue": clean_text((work.get("container-title") or [""])[0]),
                    "affiliation": "; ".join(affiliations),
                    "doi": doi,
                }
            )
        return items


class SemanticScholarSource(SourceAdapter):
    name = "semantic_scholar"
    sleep_seconds = 1.0
    endpoint = "https://api.semanticscholar.org/graph/v1/paper/search"

    def fetch(
        self,
        http: RetryHttpClient,
        query: str,
        limit: int,
        offset: int = 0,
        *,
        from_year: int | None = None,
        to_year: int | None = None,
    ) -> list[dict[str, Any]]:
        api_key = (
            os.getenv("SEMANTIC_SCHOLAR_API_KEY")
            or os.getenv("S2_API_KEY")
            or ""
        ).strip()
        headers = {"x-api-key": api_key} if api_key else None
        params: dict[str, Any] = {
            "query": query,
            "limit": max(1, min(limit, 100)),
            "offset": max(0, offset),
            "fields": "title,abstract,authors,year,publicationDate,citationCount,url,venue,externalIds,fieldsOfStudy,openAccessPdf",
        }
        if from_year is not None or to_year is not None:
            start = from_year if from_year is not None else 1900
            end = to_year if to_year is not None else 2100
            params["year"] = f"{start}-{end}"
        try:
            response = http.get(
                self.endpoint,
                params=params,
                headers=headers,
            )
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 429:
                hint = (
                    "configure or rotate SEMANTIC_SCHOLAR_API_KEY in the project root .env"
                    if not api_key
                    else "the configured key is still being rate-limited; retry later"
                )
                raise RuntimeError(
                    f"Semantic Scholar rate limited the request (HTTP 429): {hint}"
                ) from exc
            raise
        payload = response.json()
        items: list[dict[str, Any]] = []
        for paper in payload.get("data") or []:
            title = clean_text(paper.get("title"))
            if not title:
                continue
            open_access_pdf = paper.get("openAccessPdf") or {}
            citation_count = paper.get("citationCount")
            publication_date = clean_text(paper.get("publicationDate"))
            items.append(
                {
                    "title": title,
                    "abstract": clean_text(paper.get("abstract")),
                    "authors": [
                        clean_text(author.get("name"))
                        for author in (paper.get("authors") or [])
                        if clean_text(author.get("name"))
                    ],
                    "citations": max(0, safe_int(citation_count, 0) or 0),
                    "citations_known": citation_count is not None,
                    "source": "Semantic Scholar",
                    "url": clean_text(paper.get("url")),
                    "pdf_url": _safe_http_url(open_access_pdf.get("url")),
                    "source_id": clean_text(paper.get("paperId")),
                    "year": safe_int(paper.get("year")) or safe_int(publication_date[:4]),
                    "keywords": [
                        clean_text(item)
                        for item in (paper.get("fieldsOfStudy") or [])
                        if clean_text(item)
                    ],
                    "venue": clean_text(paper.get("venue")),
                    "affiliation": "",
                    "doi": normalize_doi((paper.get("externalIds") or {}).get("DOI")),
                }
            )
        return items


class ZenodoSource(SourceAdapter):
    name = "zenodo"
    sleep_seconds = 1.0
    endpoint = "https://zenodo.org/api/records"

    def fetch(
        self,
        http: RetryHttpClient,
        query: str,
        limit: int,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        page_size = max(1, min(limit, 100))
        response = http.get(
            self.endpoint,
            params={
                "q": query,
                "size": page_size,
                "page": max(1, offset // page_size + 1),
                "sort": "mostrecent",
            },
        )
        payload = response.json()
        hits_container = payload.get("hits")
        records = (
            hits_container.get("hits")
            if isinstance(hits_container, dict)
            else hits_container
        ) or []
        items: list[dict[str, Any]] = []
        for record in records:
            metadata = record.get("metadata") or {}
            title = clean_text(metadata.get("title"))
            if not title:
                continue
            creators = metadata.get("creators") or []
            authors = [
                clean_text(creator.get("name"))
                for creator in creators
                if clean_text(creator.get("name"))
            ]
            keywords = [
                clean_text(keyword)
                for keyword in (metadata.get("keywords") or [])
                if clean_text(keyword)
            ]
            published = clean_text(metadata.get("publication_date"))
            links = record.get("links") or {}
            items.append(
                {
                    "title": title,
                    "abstract": _strip_markup(metadata.get("description")),
                    "authors": authors,
                    "citations": 0,
                    "source": "Zenodo",
                    "url": clean_text(links.get("html") or record.get("doi_url") or record.get("id")),
                    "year": safe_int(published[:4]),
                    "keywords": keywords,
                    "venue": "Zenodo",
                    "affiliation": "",
                    "doi": normalize_doi(metadata.get("doi")),
                }
            )
        return items


class FigshareSource(SourceAdapter):
    name = "figshare"
    sleep_seconds = 1.0
    endpoint = "https://api.figshare.com/v2/articles/search"

    def fetch(
        self,
        http: RetryHttpClient,
        query: str,
        limit: int,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        page_size = max(1, min(limit, 100))
        response = http.get(
            self.endpoint,
            params={
                "q": query,
                "page_size": page_size,
                "page": max(1, offset // page_size + 1),
                "order": "published_date",
                "order_direction": "desc",
            },
        )
        records = response.json()
        items: list[dict[str, Any]] = []
        for record in records or []:
            title = clean_text(record.get("title"))
            if not title:
                continue
            authors = [
                clean_text(author.get("full_name"))
                for author in (record.get("authors") or [])
                if clean_text(author.get("full_name"))
            ]
            keywords = [
                clean_text(tag)
                for tag in (record.get("tags") or [])
                if clean_text(tag)
            ]
            published = clean_text(record.get("published_date"))
            items.append(
                {
                    "title": title,
                    "abstract": _strip_markup(record.get("description")),
                    "authors": authors,
                    "citations": 0,
                    "source": "Figshare",
                    "url": clean_text(record.get("url") or record.get("url_public_html")),
                    "year": safe_int(published[:4]),
                    "keywords": keywords,
                    "venue": "Figshare",
                    "affiliation": "",
                    "doi": normalize_doi(record.get("doi")),
                }
            )
        return items


class PubMedSource(SourceAdapter):
    name = "pubmed"
    sleep_seconds = 1.0

    def fetch(
        self,
        http: RetryHttpClient,
        query: str,
        limit: int,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        response = http.get(
            "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi",
            params={
                "db": "pubmed",
                "term": query,
                "retmax": max(1, min(limit, 100)),
                "retstart": max(0, offset),
                "sort": "pub+date",
                "retmode": "json",
            },
        )
        search_result = (response.json().get("esearchresult") or {})
        ids = [str(item) for item in (search_result.get("idlist") or []) if str(item)]
        if not ids:
            return []
        summary_response = http.get(
            "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi",
            params={
                "db": "pubmed",
                "id": ",".join(ids),
                "retmode": "json",
            },
        )
        result = summary_response.json().get("result") or {}
        abstracts: dict[str, str] = {}
        try:
            xml_response = http.get(
                "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi",
                params={
                    "db": "pubmed",
                    "id": ",".join(ids),
                    "retmode": "xml",
                },
            )
            root = ET.fromstring(xml_response.text)
            for article in root.findall(".//PubmedArticle"):
                pmid = clean_text(article.findtext(".//PMID"))
                if not pmid:
                    continue
                pieces = [
                    clean_text("".join(node.itertext()))
                    for node in article.findall(".//Abstract/AbstractText")
                ]
                abstracts[pmid] = " ".join(piece for piece in pieces if piece)
        except Exception:
            abstracts = {}
        items: list[dict[str, Any]] = []
        for pmid in ids:
            record = result.get(pmid) or {}
            title = clean_text(record.get("title"))
            if not title:
                continue
            authors = [
                clean_text(author.get("name"))
                for author in (record.get("authors") or [])
                if clean_text(author.get("name"))
            ]
            pubdate = clean_text(record.get("pubdate") or record.get("epubdate"))
            year_match = re.search(r"\b(19|20)\d{2}\b", pubdate)
            doi = ""
            for article_id in record.get("articleids") or []:
                if clean_text(article_id.get("idtype")).lower() == "doi":
                    doi = normalize_doi(article_id.get("value"))
                    break
            if not doi:
                doi = normalize_doi(record.get("elocationid"))
            keywords = [
                clean_text(item.get("name"))
                for item in (record.get("keywords") or [])
                if clean_text(item.get("name"))
            ]
            items.append(
                {
                    "title": title,
                    "abstract": abstracts.get(pmid, ""),
                    "authors": authors,
                    "citations": 0,
                    "source": "PubMed",
                    "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
                    "year": safe_int(year_match.group(0)) if year_match else None,
                    "keywords": keywords,
                    "venue": clean_text(record.get("fulljournalname") or record.get("source")),
                    "affiliation": "",
                    "doi": doi,
                }
            )
        return items


SOURCE_REGISTRY: dict[str, type[SourceAdapter]] = {
    "arxiv": ArxivSource,
    "openalex": OpenAlexSource,
    "crossref": CrossrefSource,
    "zenodo": ZenodoSource,
    "figshare": FigshareSource,
    "pubmed": PubMedSource,
    "semantic_scholar": SemanticScholarSource,
    "s2": SemanticScholarSource,
}


def create_source(name: str) -> SourceAdapter:
    key = name.strip().lower()
    if key not in SOURCE_REGISTRY:
        available = ", ".join(sorted(SOURCE_REGISTRY))
        raise ValueError(f"Unsupported source '{name}'. Available: {available}")
    return SOURCE_REGISTRY[key]()
