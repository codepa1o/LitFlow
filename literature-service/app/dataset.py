from __future__ import annotations

import csv
import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

from .config import Settings

TOPIC_SPECS = (
    (0, "深度学习与神经网络", "#FF6B6B"),
    (1, "自然语言处理与大模型", "#4ECDC4"),
    (2, "计算机视觉与多模态", "#45B7D1"),
    (3, "强化学习与智能体", "#96CEB4"),
    (4, "图神经网络与知识图谱", "#FFE194"),
    (5, "AI安全与可信计算", "#E6B89C"),
    (6, "分布式与边缘计算", "#C06C84"),
    (7, "软件工程与智能化开发", "#6C5B7B"),
)
TOPIC_BY_NAME = {name: (topic_id, color) for topic_id, name, color in TOPIC_SPECS}

STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "based",
    "by",
    "can",
    "for",
    "from",
    "in",
    "into",
    "is",
    "it",
    "its",
    "no",
    "not",
    "of",
    "on",
    "or",
    "our",
    "that",
    "the",
    "their",
    "this",
    "through",
    "to",
    "toward",
    "towards",
    "using",
    "via",
    "we",
    "with",
    "available",
    "unknown",
}

_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
_EDGE_QUOTES = "\"'\u201c\u201d\u2018\u2019\u00ab\u00bb"
_LATIN_TOKEN = re.compile(r"[a-z0-9]+")
_CJK_RUN = re.compile(r"[\u4e00-\u9fff]+")
_NON_KEY_CHARS = re.compile(r"[^a-z0-9\u4e00-\u9fff]+")


def clean_text(value: Any) -> str:
    if value is None:
        return ""
    text = _CONTROL_CHARS.sub(" ", str(value).replace("\u00a0", " "))
    text = re.sub(r"\s+", " ", text).strip()
    while text and text[0] in _EDGE_QUOTES:
        text = text[1:].lstrip()
    while text and text[-1] in _EDGE_QUOTES:
        text = text[:-1].rstrip()
    return text


_ABSTRACT_PLACEHOLDERS = {
    "no abstract available",
    "abstract not available",
    "no abstract",
    "n/a",
    "na",
    "none",
    "null",
    "unknown",
}


def is_abstract_placeholder(value: Any) -> bool:
    text = clean_text(value).strip(" .")
    return not text or text.lower() in _ABSTRACT_PLACEHOLDERS


def normalize_key(value: Any) -> str:
    return _NON_KEY_CHARS.sub("", clean_text(value).lower())


def safe_int(value: Any, default: int | None = None) -> int | None:
    if value is None or value == "":
        return default
    try:
        return int(float(str(value).strip().strip('"')))
    except (TypeError, ValueError):
        return default


def safe_year(value: Any) -> int | None:
    year = safe_int(value)
    if year is None:
        return None
    max_year = datetime.now().year + 1
    return year if 1900 <= year <= max_year else None


def safe_float(value: Any, default: float = 0.0) -> float:
    if value is None or value == "":
        return default
    try:
        return float(str(value).strip().strip('"'))
    except (TypeError, ValueError):
        return default


def tokenize(text: Any, *, drop_stopwords: bool = True) -> list[str]:
    lowered = clean_text(text).lower()
    if not lowered:
        return []
    tokens = _LATIN_TOKEN.findall(lowered)
    for run in _CJK_RUN.findall(lowered):
        tokens.extend(run)
        tokens.extend(run[index : index + 2] for index in range(len(run) - 1))
    if drop_stopwords:
        tokens = [token for token in tokens if token not in STOPWORDS]
    return tokens


def latin_tokens(text: Any) -> list[str]:
    return _LATIN_TOKEN.findall(clean_text(text).lower())


def split_authors(value: Any) -> list[str]:
    text = clean_text(value)
    if not text:
        return []
    result: list[str] = []
    for item in re.split(r"[;；]", text):
        name = clean_text(item).strip(" ,;；")
        if name and name.lower() not in {"no authors", "unknown", "no author available"}:
            result.append(name)
    return list(dict.fromkeys(result))


def split_keywords(value: Any) -> list[str]:
    text = clean_text(value)
    if not text:
        return []
    result: list[str] = []
    for item in re.split(r"[;,；，]", text):
        keyword = clean_text(item)
        if keyword and keyword.lower() not in {"no keywords", "unknown"}:
            result.append(keyword)
    return list(dict.fromkeys(result))


@dataclass
class Topic:
    id: int
    name: str
    color: str
    title: str
    keywords: list[str] = field(default_factory=list)
    paper_count: int = 0
    avg_year: float = 0.0
    total_citations: int = 0
    hotness: float = 0.0
    influence: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "color": self.color,
            "title": self.title,
            "keywords": self.keywords,
            "paperCount": self.paper_count,
            "avgYear": round(self.avg_year, 2),
            "totalCitations": self.total_citations,
            "hotness": round(self.hotness, 2),
            "influence": round(self.influence, 2),
        }


@dataclass
class Paper:
    id: str
    title: str
    abstract: str
    authors: str
    authors_list: list[str]
    citations: int
    source: str
    url: str
    year: int | None
    keywords: str
    keywords_list: list[str]
    venue: str
    affiliation: str
    subdomain: str
    topic_id: int
    topic_name: str
    membership: float
    index: int
    doi: str = ""
    pdf_url: str = ""
    author_relation_notes: str = ""
    added_at: Any = None
    added_via: str = ""
    source_query: str = ""
    last_seen_at: Any = None

    def to_public_dict(
        self,
        *,
        topic_color: str = "",
        abstract_limit: int = 420,
        score: float | None = None,
    ) -> dict[str, Any]:
        abstract = self.abstract
        if abstract_limit and len(abstract) > abstract_limit:
            abstract = abstract[:abstract_limit].rstrip() + "…"
        result: dict[str, Any] = {
            "id": self.id,
            "title": self.title,
            "abstract": abstract,
            "authors": self.authors,
            "citations": self.citations,
            "source": self.source,
            "url": self.url,
            "pdfUrl": self.pdf_url,
            "year": self.year,
            "keywords": self.keywords,
            "venue": self.venue,
            "doi": self.doi,
            "topicId": self.topic_id,
            "topicName": self.topic_name,
            "topicColor": topic_color,
            "membershipStrength": round(self.membership, 4),
        }
        if score is not None:
            result["similarity"] = round(float(score), 6)
        return result


class SemanticIndex:
    """Small in-process vector index: TF-IDF cosine plus optional GloVe subset."""

    def __init__(self, papers: list[Paper], glove_subset_path: Path | None = None) -> None:
        self.papers = papers
        self.postings: dict[str, list[tuple[int, float]]] = defaultdict(list)
        self.doc_norms: list[float] = [0.0] * len(papers)
        self.idf: dict[str, float] = {}
        self._searchable: list[str] = []
        self._build_tfidf()
        self.glove_vocab: dict[str, int] = {}
        self.glove_vectors = None
        self.paper_glove = None
        self.glove_loaded = False
        if glove_subset_path and glove_subset_path.is_file():
            self._load_glove_subset(glove_subset_path)

    @property
    def engine(self) -> str:
        return "tfidf+glove" if self.glove_loaded else "tfidf-hybrid"

    def _paper_weighted_terms(self, paper: Paper) -> Counter[str]:
        counts: Counter[str] = Counter()
        for token in tokenize(paper.title):
            counts[token] += 3.0
        for keyword in paper.keywords_list:
            for token in tokenize(keyword):
                counts[token] += 2.0
        for token in tokenize(paper.topic_name):
            counts[token] += 2.0
        for token in tokenize(paper.abstract):
            counts[token] += 1.0
        return counts

    def _build_tfidf(self) -> None:
        documents = [self._paper_weighted_terms(paper) for paper in self.papers]
        df: Counter[str] = Counter()
        for document in documents:
            df.update(document.keys())
        total = max(1, len(documents))
        self.idf = {
            token: 1.0 + math.log((total + 1.0) / (frequency + 1.0))
            for token, frequency in df.items()
        }
        for index, (paper, document) in enumerate(zip(self.papers, documents, strict=True)):
            weighted: list[tuple[str, float]] = []
            square_sum = 0.0
            for token, raw_weight in document.items():
                value = (1.0 + math.log(max(1.0, raw_weight))) * self.idf.get(token, 1.0)
                weighted.append((token, value))
                square_sum += value * value
            norm = math.sqrt(square_sum) or 1.0
            self.doc_norms[index] = norm
            for token, value in weighted:
                self.postings[token].append((index, value / norm))
            self._searchable.append(
                clean_text(f"{paper.title} {paper.abstract} {paper.keywords} {paper.topic_name}").lower()
            )

    def _load_glove_subset(self, path: Path) -> None:
        try:
            import numpy as np

            data = np.load(path, allow_pickle=False)
            tokens = [str(item) for item in data["tokens"].tolist()]
            vectors = data["vectors"].astype("float32")
            if len(tokens) != vectors.shape[0] or vectors.ndim != 2:
                return
            self.glove_vocab = {token: index for index, token in enumerate(tokens)}
            self.glove_vectors = vectors
            self.glove_loaded = True
            self.paper_glove = self._build_paper_glove(vectors)
        except Exception:
            self.glove_loaded = False
            self.glove_vocab = {}
            self.glove_vectors = None
            self.paper_glove = None

    def _embed_text(self, text: str, repeat: int = 1):
        import numpy as np

        if not self.glove_loaded or self.glove_vectors is None:
            return None
        indexes = [
            self.glove_vocab[token]
            for token in latin_tokens(text) * repeat
            if token in self.glove_vocab
        ]
        if not indexes:
            return None
        vector = self.glove_vectors[indexes].mean(axis=0)
        norm = float(np.linalg.norm(vector))
        return vector / norm if norm > 1e-9 else None

    def _build_paper_glove(self, vectors):
        import numpy as np

        matrix = np.zeros((len(self.papers), vectors.shape[1]), dtype="float32")
        for index, paper in enumerate(self.papers):
            pieces: list[Any] = []
            title_vector = self._embed_text(paper.title) if self.glove_loaded else None
            body_vector = self._embed_text(f"{paper.abstract} {paper.keywords}") if self.glove_loaded else None
            if title_vector is not None:
                pieces.append(title_vector * 1.6)
            if body_vector is not None:
                pieces.append(body_vector)
            if pieces:
                merged = sum(pieces)
                norm = float(np.linalg.norm(merged))
                if norm > 1e-9:
                    matrix[index] = merged / norm
        return matrix

    def search(self, query: str, limit: int = 10) -> list[dict[str, Any]]:
        query = clean_text(query)
        if not query or not self.papers:
            return []
        tokens = tokenize(query)
        if not tokens:
            return []
        query_counts = Counter(tokens)
        query_weights: dict[str, float] = {
            token: (1.0 + math.log(count)) * self.idf.get(token, 1.4)
            for token, count in query_counts.items()
        }
        query_norm = math.sqrt(sum(value * value for value in query_weights.values())) or 1.0
        scores: dict[int, float] = defaultdict(float)
        for token, weight in query_weights.items():
            for index, document_weight in self.postings.get(token, ()):
                scores[index] += (weight / query_norm) * document_weight

        phrase_query = re.sub(r"\s+", " ", query.lower()).strip()
        glove_query = self._embed_text(query) if self.glove_loaded else None
        if glove_query is not None and self.paper_glove is not None:
            import numpy as np

            glove_scores = np.maximum(0.0, self.paper_glove @ glove_query)
        else:
            glove_scores = None

        candidates: list[tuple[float, float, int]] = []
        candidate_indexes = set(scores.keys())
        if glove_scores is not None:
            candidate_indexes.update(int(item) for item in glove_scores.argsort()[-max(limit * 4, 40) :][::-1])
        for index in candidate_indexes:
            lexical = max(0.0, scores.get(index, 0.0))
            if len(phrase_query) >= 3 and phrase_query in self._searchable[index]:
                lexical = min(1.0, lexical + 0.08)
            vector_score = float(glove_scores[index]) if glove_scores is not None else 0.0
            combined = lexical * 0.72 + vector_score * 0.28 if glove_scores is not None else lexical
            if combined > 1e-6:
                candidates.append((combined, lexical, index))
        candidates.sort(
            key=lambda item: (
                -item[0],
                -(self.papers[item[2]].citations or 0),
                -(self.papers[item[2]].year or 0),
                item[2],
            )
        )
        results: list[dict[str, Any]] = []
        for combined, lexical, index in candidates[: max(1, min(limit, 50))]:
            paper = self.papers[index]
            results.append(
                {
                    "paper": paper,
                    "similarity": min(1.0, combined),
                    "lexicalSimilarity": min(1.0, lexical),
                    "vectorSimilarity": (
                        float(glove_scores[index]) if glove_scores is not None else 0.0
                    ),
                }
            )
        return results


class LiteratureDataset:
    def __init__(
        self,
        settings: Settings,
        snapshot: dict[str, Any] | None = None,
    ) -> None:
        self.settings = settings
        self._snapshot = snapshot
        self.topics: dict[int, Topic] = {}
        self.papers: list[Paper] = []
        self.evolution: dict[str, Any] = {"years": [], "series": []}
        self.semantic = SemanticIndex([])
        self.topic_similarity: dict[tuple[int, int], float] = {}
        self.missing_abstracts = 0
        self.cleaned_title_count = 0
        self._load()

    def _load(self) -> None:
        self.topics = {
            topic_id: Topic(
                id=topic_id,
                name=name,
                color=color,
                title=name,
            )
            for topic_id, name, color in TOPIC_SPECS
        }
        if self._snapshot is not None:
            paper_topic_map: dict[str, tuple[int, float]] = {}
            raw_papers = [
                item
                for item in (self._snapshot.get("papers") or [])
                if isinstance(item, dict)
            ]
        else:
            paper_topic_map = self._load_paper_topic_map()
            raw_papers = self._load_raw_papers()
        for index, raw in enumerate(raw_papers):
            raw_title = str(raw.get("title") or "")
            title = clean_text(raw_title)
            if title != raw_title.strip():
                self.cleaned_title_count += 1
            if not title:
                title = f"Untitled paper {index + 1}"
            key = normalize_key(title)
            mapped = paper_topic_map.get(key)
            subdomain = clean_text(raw.get("subdomain"))
            if self._snapshot is not None and raw.get("topicId") is not None:
                parsed_topic = safe_int(raw.get("topicId"), None)
                topic_id = parsed_topic if parsed_topic is not None else -1
                membership = safe_float(raw.get("membership"), 1.0)
            elif mapped is not None:
                topic_id, membership = mapped
            elif subdomain in TOPIC_BY_NAME:
                topic_id, _ = TOPIC_BY_NAME[subdomain]
                membership = 1.0
            else:
                topic_id, membership = -1, 0.0
            topic_name = self.topics[topic_id].name if topic_id in self.topics else "未分类"
            authors_list = split_authors(raw.get("authors"))
            keywords_list = split_keywords(raw.get("keywords"))
            abstract = clean_text(raw.get("abstract"))
            if is_abstract_placeholder(abstract):
                abstract = ""
            if not abstract:
                self.missing_abstracts += 1
            paper = Paper(
                id=clean_text(raw.get("id")) or f"p-{index + 1:04d}",
                title=title,
                abstract=abstract,
                authors="; ".join(authors_list),
                authors_list=authors_list,
                citations=safe_int(raw.get("citations"), 0) or 0,
                source=clean_text(raw.get("source")),
                url=clean_text(raw.get("url")),
                year=safe_year(raw.get("year")),
                keywords=", ".join(keywords_list),
                keywords_list=keywords_list,
                venue=clean_text(raw.get("venue")),
                affiliation=clean_text(raw.get("affiliationText")),
                subdomain=subdomain,
                topic_id=topic_id,
                topic_name=topic_name,
                membership=max(0.0, min(1.0, membership)),
                index=index,
                doi=clean_text(raw.get("doi")).lower(),
                pdf_url=clean_text(raw.get("pdfUrl") or raw.get("pdf_url")),
                author_relation_notes=clean_text(
                    raw.get("authorRelationNotes") or raw.get("author_relation_notes")
                ),
                added_at=raw.get("addedAt") or raw.get("added_at"),
                added_via=clean_text(raw.get("addedVia") or raw.get("added_via")),
                source_query=clean_text(raw.get("sourceQuery") or raw.get("source_query")),
                last_seen_at=raw.get("lastSeenAt") or raw.get("last_seen_at"),
            )
            self.papers.append(paper)
        self._compute_topic_stats()
        snapshot_evolution = (
            self._snapshot.get("evolution") if self._snapshot is not None else None
        )
        if self._snapshot is not None and self._snapshot.get("deriveEvolution"):
            years, series = self._derive_evolution()
            self.evolution = {"years": years, "series": series}
        elif snapshot_evolution and snapshot_evolution.get("years"):
            self.evolution = snapshot_evolution
        else:
            self.evolution = self._load_evolution()
        self.topic_similarity = self._compute_topic_similarity()
        self.semantic = SemanticIndex(self.papers, self.settings.glove_subset_path)

    def _load_raw_papers(self) -> list[dict[str, Any]]:
        path = self.settings.papers_path
        if not path.is_file():
            raise FileNotFoundError(f"papers dataset not found: {path}")
        with path.open("r", encoding="utf-8-sig") as handle:
            payload = json.load(handle)
        if isinstance(payload, dict):
            papers = payload.get("papers") or []
        elif isinstance(payload, list):
            papers = payload
        else:
            papers = []
        return [item for item in papers if isinstance(item, dict)]

    def _load_paper_topic_map(self) -> dict[str, tuple[int, float]]:
        path = self.settings.paper_topics_path
        if not path.is_file():
            return {}
        mapping: dict[str, tuple[int, float]] = {}
        try:
            with path.open("r", encoding="utf-8-sig", newline="") as handle:
                reader = csv.DictReader(handle)
                for row in reader:
                    title = clean_text(row.get("title") or row.get("paper_title") or "")
                    topic_id = safe_int(row.get("topic_id"), None)
                    if not title or topic_id not in self.topics:
                        continue
                    mapping[normalize_key(title)] = (
                        topic_id,
                        max(0.0, min(1.0, safe_float(row.get("probability"), 1.0))),
                    )
        except csv.Error:
            return mapping
        return mapping

    def _compute_topic_stats(self) -> None:
        topic_papers: dict[int, list[Paper]] = defaultdict(list)
        for paper in self.papers:
            if paper.topic_id in self.topics:
                topic_papers[paper.topic_id].append(paper)
        max_count = max((len(items) for items in topic_papers.values()), default=1) or 1
        token_counts: dict[int, Counter[str]] = {}
        for topic_id, topic in self.topics.items():
            items = topic_papers.get(topic_id, [])
            years = [paper.year for paper in items if paper.year]
            total_citations = sum(paper.citations for paper in items)
            topic.paper_count = len(items)
            topic.avg_year = sum(years) / len(years) if years else 0.0
            topic.total_citations = total_citations
            topic.hotness = round(
                30.0
                + 50.0 * (len(items) / max_count)
                + 20.0 * min(1.0, math.log1p(total_citations) / 10.0),
                2,
            )
            topic.influence = round(
                min(100.0, 20.0 * math.log1p(total_citations) + len(items) / 10.0),
                2,
            )
            counter: Counter[str] = Counter()
            for paper in items:
                counter.update(token for token in tokenize(paper.title) if len(token) >= 3 or len(token) == 2)
            token_counts[topic_id] = counter
        for topic_id, topic in self.topics.items():
            topic.keywords = [token for token, _ in token_counts[topic_id].most_common(8)]

    def _load_evolution(self) -> dict[str, Any]:
        path = self.settings.evolution_path
        years: list[int] = []
        series: list[dict[str, Any]] = []
        if path.is_file():
            try:
                with path.open("r", encoding="utf-8-sig", newline="") as handle:
                    rows = [row for row in csv.reader(handle) if row and any(cell.strip() for cell in row)]
                if len(rows) >= 2:
                    header = [cell.strip() for cell in rows[0]]
                    year_column = next(
                        (index for index, name in enumerate(header) if name.lower() == "year"),
                        None,
                    )
                    topic_columns: list[tuple[int, int]] = []
                    for column, name in enumerate(header):
                        match = re.fullmatch(r"(?i)topic_(\d+)", name)
                        if match:
                            topic_columns.append((int(match.group(1)), column))
                    topic_columns.sort()
                    values: dict[int, list[float]] = {topic_id: [] for topic_id, _ in topic_columns}
                    for row in rows[1:]:
                        if year_column is None or year_column >= len(row):
                            continue
                        year_value = safe_int(row[year_column])
                        if year_value is None:
                            continue
                        years.append(year_value)
                        for topic_id, column in topic_columns:
                            cell = row[column] if column < len(row) else ""
                            values[topic_id].append(safe_float(cell))
                    for topic_id, _ in topic_columns:
                        topic = self.topics.get(topic_id)
                        series.append(
                            {
                                "topicId": topic_id,
                                "name": topic.name if topic else f"主题 {topic_id}",
                                "color": topic.color if topic else "#888888",
                                "values": values[topic_id],
                            }
                        )
            except (OSError, csv.Error):
                years, series = [], []
        if not years:
            years, series = self._derive_evolution()
        return {"years": years, "series": series}

    def _derive_evolution(self) -> tuple[list[int], list[dict[str, Any]]]:
        years = sorted({paper.year for paper in self.papers if paper.year})
        if not years:
            return [], []
        counts: dict[int, list[float]] = {topic_id: [] for topic_id in self.topics}
        for year in years:
            annual = [paper for paper in self.papers if paper.year == year]
            total = len(annual) or 1
            for topic_id in self.topics:
                value = sum(1 for paper in annual if paper.topic_id == topic_id) / total
                counts[topic_id].append(round(value, 6))
        series = [
            {
                "topicId": topic.id,
                "name": topic.name,
                "color": topic.color,
                "values": counts[topic.id],
            }
            for topic in self.topics.values()
        ]
        return years, series

    def _compute_topic_similarity(self) -> dict[tuple[int, int], float]:
        vectors: dict[int, list[float]] = {}
        for item in self.evolution.get("series", []):
            values = [float(value) for value in item.get("values", [])]
            if values:
                mean = sum(values) / len(values)
                vectors[int(item["topicId"])] = [value - mean for value in values]
        result: dict[tuple[int, int], float] = {}
        for left in self.topics:
            for right in self.topics:
                if left >= right:
                    continue
                left_vector = vectors.get(left, [])
                right_vector = vectors.get(right, [])
                if left_vector and len(left_vector) == len(right_vector):
                    dot = sum(a * b for a, b in zip(left_vector, right_vector, strict=True))
                    norm_left = math.sqrt(sum(a * a for a in left_vector))
                    norm_right = math.sqrt(sum(b * b for b in right_vector))
                    similarity = dot / (norm_left * norm_right) if norm_left and norm_right else 0.0
                else:
                    similarity = 0.0
                result[(left, right)] = round(max(0.0, min(1.0, similarity)), 4)
        return result

    def overview(self) -> dict[str, Any]:
        years = [paper.year for paper in self.papers if paper.year is not None]
        authors = {name for paper in self.papers for name in paper.authors_list}
        return {
            "paperCount": len(self.papers),
            "topicCount": len([topic for topic in self.topics.values() if topic.paper_count > 0]),
            "authorCount": len(authors),
            "yearMin": min(years) if years else None,
            "yearMax": max(years) if years else None,
            "citationTotal": sum(paper.citations for paper in self.papers),
            "topics": [topic.to_dict() for topic in self.topics.values()],
            "dataQuality": {
                "missingAbstracts": self.missing_abstracts,
                "cleanedTitles": self.cleaned_title_count,
            },
            "search": {
                "semanticEngine": self.semantic.engine,
                "gloveLoaded": self.semantic.glove_loaded,
            },
        }

    def topic_dict(self, topic_id: int) -> dict[str, Any] | None:
        topic = self.topics.get(topic_id)
        return topic.to_dict() if topic else None

    def keyword_search_local(self, query: str, limit: int = 10) -> dict[str, Any]:
        query = clean_text(query)
        if not query:
            return {"query": "", "topics": [], "source": "local-fallback"}
        lowered = query.lower()
        query_tokens = set(tokenize(query))
        grouped: dict[int, list[tuple[float, Paper]]] = defaultdict(list)
        for paper in self.papers:
            score = 0.0
            if lowered in paper.title.lower():
                score += 5.0
            if lowered in paper.keywords.lower():
                score += 3.0
            if lowered in paper.topic_name.lower():
                score += 2.0
            if lowered in paper.abstract.lower():
                score += 1.0
            if query_tokens:
                title_tokens = set(tokenize(paper.title))
                keyword_tokens = set(tokenize(paper.keywords))
                score += 0.8 * len(query_tokens & title_tokens)
                score += 0.4 * len(query_tokens & keyword_tokens)
            if score > 0:
                grouped[paper.topic_id].append((score, paper))
        topics: list[dict[str, Any]] = []
        for topic_id, items in grouped.items():
            items.sort(key=lambda pair: (-pair[0], -pair[1].citations, -(pair[1].year or 0)))
            topic = self.topics.get(topic_id)
            topics.append(
                {
                    "topicId": topic_id,
                    "topicName": topic.name if topic else "未分类",
                    "topicHotness": topic.hotness if topic else 0.0,
                    "topicInfluence": topic.influence if topic else 0.0,
                    "total": len(items),
                    "papers": [
                        paper.to_public_dict(
                            topic_color=topic.color if topic else "#888888",
                            score=score,
                        )
                        for score, paper in items[:limit]
                    ],
                }
            )
        topics.sort(key=lambda item: (-item["topicHotness"], -item["topicInfluence"], item["topicId"]))
        return {"query": query, "topics": topics[:20], "source": "local-fallback"}

    def semantic_search(self, query: str, limit: int = 10) -> dict[str, Any]:
        results = self.semantic.search(query, limit)
        papers = []
        for item in results:
            paper: Paper = item["paper"]
            topic = self.topics.get(paper.topic_id)
            public = paper.to_public_dict(
                topic_color=topic.color if topic else "#888888",
                score=item["similarity"],
            )
            public["lexicalSimilarity"] = round(item["lexicalSimilarity"], 6)
            public["vectorSimilarity"] = round(item["vectorSimilarity"], 6)
            papers.append(public)
        return {
            "query": clean_text(query),
            "engine": self.semantic.engine,
            "glove": self.semantic.glove_loaded,
            "papers": papers,
        }

    def build_context(self, topic: str, k: int = 8) -> dict[str, Any]:
        cleaned = clean_text(topic)
        if not cleaned:
            return {"topic": "", "context": "", "papers": []}
        tokens = tokenize(cleaned)
        scored: list[tuple[float, Paper]] = []
        lowered = cleaned.lower()
        for paper in self.papers:
            title = paper.title.lower()
            abstract = paper.abstract.lower()
            keywords = paper.keywords.lower()
            topic_name = paper.topic_name.lower()
            score = 0.0
            if lowered in title:
                score += 4.0
            if lowered in keywords:
                score += 3.0
            if lowered in topic_name:
                score += 2.5
            if lowered in abstract:
                score += 1.5
            for token in tokens:
                if token in title:
                    score += 3.0
                if token in keywords:
                    score += 2.0
                if token in abstract:
                    score += 1.0
                if token in topic_name:
                    score += 1.5
            if score > 0:
                score += math.log10(1 + max(0, paper.citations))
                score += min(1.5, max(0.0, (paper.year or 2015) - 2015) * 0.08)
                scored.append((score, paper))
        if not scored:
            for item in self.semantic.search(cleaned, max(k * 2, 10)):
                scored.append((item["similarity"], item["paper"]))
        scored.sort(key=lambda pair: (-pair[0], -(pair[1].year or 0), -pair[1].citations))
        selected = [paper for _, paper in scored[: max(1, min(k, 20))]]
        context_lines = [
            f"研究主题：{cleaned}",
            "任务：基于本地数据集中与主题最相关的代表论文整理可追溯的综述上下文。",
            "",
        ]
        if not selected:
            context_lines.append("未在本地论文数据中检索到与该主题明显匹配的代表论文。")
        else:
            context_lines.append("代表论文汇总：")
            for index, paper in enumerate(selected, start=1):
                context_lines.append(f"S{index}. 《{paper.title}》")
                if paper.year:
                    context_lines.append(f"   年份：{paper.year}")
                if paper.venue:
                    context_lines.append(f"   发表载体：{paper.venue}")
                if paper.source:
                    context_lines.append(f"   来源：{paper.source}")
                context_lines.append(f"   引用：{paper.citations}")
                if paper.url:
                    context_lines.append(f"   链接：{paper.url}")
                abstract = paper.abstract[:640] + ("…" if len(paper.abstract) > 640 else "")
                if abstract:
                    context_lines.append(f"   摘要：{abstract}")
                context_lines.append("")
        return {
            "topic": cleaned,
            "context": "\n".join(context_lines).strip(),
            "papers": [
                paper.to_public_dict(
                    topic_color=self.topics.get(paper.topic_id).color
                    if paper.topic_id in self.topics
                    else "#888888",
                    abstract_limit=520,
                )
                for paper in selected
            ],
        }

    def graph_explore(
        self,
        *,
        query: str = "",
        topic_id: int | None = None,
        limit: int = 36,
    ) -> dict[str, Any]:
        query = clean_text(query)
        limit = max(12, min(limit, 60))
        selected_topics: list[Topic] = []
        if topic_id in self.topics:
            selected_topics.append(self.topics[topic_id])
            related = sorted(
                (
                    (similarity, other_id)
                    for (left, right), similarity in self.topic_similarity.items()
                    for other_id in ((right,) if left == topic_id else (left,) if right == topic_id else ())
                ),
                reverse=True,
            )
            for _, other_id in related[:2]:
                if self.topics[other_id] not in selected_topics:
                    selected_topics.append(self.topics[other_id])
        elif query:
            lowered = query.lower()
            matched_scores: Counter[int] = Counter()
            for paper in self.papers:
                if lowered in paper.title.lower() or lowered in paper.keywords.lower():
                    matched_scores[paper.topic_id] += 2
                if lowered in paper.abstract.lower():
                    matched_scores[paper.topic_id] += 1
            for topic in self.topics.values():
                if lowered in topic.name.lower() or any(lowered in word.lower() for word in topic.keywords):
                    matched_scores[topic.id] += 4
            for current_topic_id, _ in matched_scores.most_common(5):
                if current_topic_id in self.topics:
                    selected_topics.append(self.topics[current_topic_id])
            if not selected_topics:
                selected_topics = sorted(
                    self.topics.values(),
                    key=lambda topic: (-topic.hotness, topic.id),
                )[:4]
        else:
            selected_topics = sorted(
                [topic for topic in self.topics.values() if topic.paper_count > 0],
                key=lambda topic: (-topic.hotness, topic.id),
            )[:6]

        selected_topic_ids = {topic.id for topic in selected_topics}
        max_papers = max(4, min(30, limit - len(selected_topics)))
        per_topic = max(2, max_papers // max(1, len(selected_topics)))
        chosen_papers: list[Paper] = []
        for topic in selected_topics:
            candidates = [paper for paper in self.papers if paper.topic_id == topic.id]
            if query:
                lowered = query.lower()
                candidates.sort(
                    key=lambda paper: (
                        -int(lowered in paper.title.lower()),
                        -int(lowered in paper.keywords.lower()),
                        -paper.citations,
                        -(paper.year or 0),
                    )
                )
            else:
                candidates.sort(key=lambda paper: (-paper.citations, -(paper.year or 0), paper.id))
            chosen_papers.extend(candidates[:per_topic])
        chosen_papers = sorted(
            {paper.id: paper for paper in chosen_papers}.values(),
            key=lambda paper: (-paper.citations, -(paper.year or 0)),
        )[:max_papers]

        author_stats: dict[str, dict[str, int]] = {}
        for paper in chosen_papers:
            for author in paper.authors_list:
                stat = author_stats.setdefault(author, {"papers": 0, "citations": 0})
                stat["papers"] += 1
                stat["citations"] += paper.citations
        top_authors = sorted(
            author_stats.items(),
            key=lambda pair: (-pair[1]["papers"], -pair[1]["citations"], pair[0]),
        )[:8]

        nodes: list[dict[str, Any]] = []
        edges: list[dict[str, Any]] = []
        for topic in selected_topics:
            nodes.append(
                {
                    "id": f"topic:{topic.id}",
                    "label": topic.name,
                    "type": "topic",
                    "color": topic.color,
                    "meta": {
                        "topicId": topic.id,
                        "paperCount": topic.paper_count,
                        "hotness": topic.hotness,
                        "influence": topic.influence,
                        "keywords": topic.keywords,
                    },
                }
            )
        for paper in chosen_papers:
            topic = self.topics.get(paper.topic_id)
            nodes.append(
                {
                    "id": f"paper:{paper.id}",
                    "label": paper.title,
                    "shortLabel": paper.title if len(paper.title) <= 42 else paper.title[:40] + "…",
                    "type": "paper",
                    "color": topic.color if topic else "#888888",
                    "meta": {
                        "paperId": paper.id,
                        "year": paper.year,
                        "citations": paper.citations,
                        "venue": paper.venue,
                        "topicName": paper.topic_name,
                        "url": paper.url,
                    },
                }
            )
            edges.append(
                {
                    "source": f"topic:{paper.topic_id}",
                    "target": f"paper:{paper.id}",
                    "label": "包含",
                    "type": "topic-paper",
                }
            )
        selected_author_names = {name for name, _ in top_authors}
        for author, stat in top_authors:
            nodes.append(
                {
                    "id": f"author:{hashlib.sha1(author.encode('utf-8')).hexdigest()[:10]}",
                    "label": author,
                    "type": "author",
                    "color": "#94a3b8",
                    "meta": {"papers": stat["papers"], "citations": stat["citations"]},
                }
            )
        for paper in chosen_papers:
            for author in paper.authors_list:
                if author in selected_author_names:
                    author_id = f"author:{hashlib.sha1(author.encode('utf-8')).hexdigest()[:10]}"
                    edges.append(
                        {
                            "source": f"paper:{paper.id}",
                            "target": author_id,
                            "label": "作者",
                            "type": "paper-author",
                        }
                    )
        for left_pos, left in enumerate(selected_topics):
            for right in selected_topics[left_pos + 1 :]:
                pair = (min(left.id, right.id), max(left.id, right.id))
                similarity = self.topic_similarity.get(pair, 0.0)
                if similarity >= 0.35:
                    edges.append(
                        {
                            "source": f"topic:{left.id}",
                            "target": f"topic:{right.id}",
                            "label": f"演化相似度 {similarity:.2f}",
                            "type": "topic-topic",
                            "weight": similarity,
                        }
                    )
        return {
            "query": query,
            "topicId": topic_id if topic_id in selected_topic_ids else None,
            "nodes": nodes,
            "edges": edges,
            "stats": {
                "nodes": len(nodes),
                "edges": len(edges),
                "topics": len(selected_topics),
                "papers": len(chosen_papers),
                "authors": len(top_authors),
            },
        }

    def evolution_payload(self) -> dict[str, Any]:
        return {
            "years": list(self.evolution.get("years", [])),
            "series": [
                {
                    "topicId": int(series["topicId"]),
                    "name": series["name"],
                    "color": series["color"],
                    "values": [float(value) for value in series["values"]],
                }
                for series in self.evolution.get("series", [])
            ],
        }

    def dataset_fingerprint(self) -> str:
        hasher = hashlib.sha256()
        for paper in self.papers:
            hasher.update(paper.id.encode())
            hasher.update(paper.title.encode("utf-8", errors="ignore"))
            hasher.update(str(paper.year).encode())
            hasher.update(str(paper.topic_id).encode())
        return hasher.hexdigest()[:20]

    def iter_batches(self, items: Iterable[Any], size: int = 150) -> Iterable[list[Any]]:
        batch: list[Any] = []
        for item in items:
            batch.append(item)
            if len(batch) >= size:
                yield batch
                batch = []
        if batch:
            yield batch
