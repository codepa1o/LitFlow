from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from .dataset import LiteratureDataset, Paper, normalize_key, tokenize

_GENERIC_TERMS = {
    "about", "above", "across", "after", "again", "against", "algorithm", "algorithms",
    "also", "among", "analysis", "approach", "approaches", "based", "been", "before",
    "being", "between", "both", "can", "could", "data", "different", "during", "each",
    "framework", "from", "have", "into", "its", "method", "methods", "model", "models",
    "more", "most", "new", "novel", "only", "other", "our", "over", "paper", "performance",
    "problem", "research", "results", "show", "such", "study", "system", "systems", "than",
    "that", "their", "these", "this", "through", "time", "under", "using", "very", "where",
    "which", "while", "with", "within", "without", "work", "works", "year", "years",
}

_GENERIC_TERMS.update({
    "biology", "business", "chemistry", "clinical", "computer", "computer science",
    "economics", "education", "engineering", "environmental science", "geography",
    "however", "humanities", "information", "large", "materials science", "mathematics",
    "medicine", "medical", "patient", "process",
    "patients", "philosophy", "physics", "political science", "psychology", "science",
    "social science", "sociology", "technology", "crossref", "unknown", "unknown venue",
    "various institutions", "various institutions crossref", "unknown institution",
})

_TOPIC_FALLBACK_COLORS = (
    "#6366f1", "#06b6d4", "#10b981", "#f59e0b", "#f43f5e", "#8b5cf6", "#0ea5e9", "#ec4899",
)


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    text = str(value).strip()
    return text or None


def _valid_term(term: str) -> bool:
    return (
        3 <= len(term) <= 48
        and term not in _GENERIC_TERMS
        and "crossref" not in term
        and not term.startswith("unknown venue")
        and any(ch.isalpha() for ch in term)
    )


def _top_items(counter: Counter[str], limit: int) -> list[dict[str, Any]]:
    total = sum(counter.values()) or 1
    return [
        {"name": name or "未标注", "count": count, "share": round(count / total, 4)}
        for name, count in counter.most_common(limit)
    ]


def _paper_ref(paper: Paper, color: str, *, added_at: Any = None) -> dict[str, Any]:
    return {
        "id": paper.id,
        "title": paper.title,
        "year": paper.year,
        "citations": paper.citations,
        "doi": paper.doi or None,
        "url": paper.url or None,
        "pdfUrl": paper.pdf_url or None,
        "venue": paper.venue or None,
        "source": paper.source or None,
        "topicId": paper.topic_id,
        "topicName": paper.topic_name,
        "topicColor": color,
        "authors": paper.authors_list[:8],
        "addedAt": _iso(added_at),
        "addedVia": paper.added_via or None,
        "sourceQuery": paper.source_query or None,
    }


def _stratified_year_sample(papers: list[Paper], limit: int = 250) -> list[Paper]:
    """按年份分层抽样，确保引用与年份散点覆盖每个有数据的年份。"""
    if limit <= 0:
        return []
    valid = [paper for paper in papers if paper.year is not None]
    if len(valid) <= limit:
        return valid

    buckets: dict[int, list[Paper]] = defaultdict(list)
    for paper in valid:
        buckets[int(paper.year)].append(paper)
    years = sorted(buckets)

    if limit < len(years):
        indexes = {
            round(index * (len(years) - 1) / max(1, limit - 1))
            for index in range(limit)
        }
        years = [year for index, year in enumerate(years) if index in indexes]
        quotas = {year: 1 for year in years}
    else:
        quotas = {year: 1 for year in years}
        remaining = limit - len(years)
        while remaining > 0:
            candidates = [year for year in years if quotas[year] < len(buckets[year])]
            if not candidates:
                break
            year = max(
                candidates,
                key=lambda item: (len(buckets[item]) / (quotas[item] + 1), -item),
            )
            quotas[year] += 1
            remaining -= 1

    selected: list[Paper] = []
    for year in years:
        ordered = sorted(
            buckets[year],
            key=lambda paper: (-paper.citations, paper.title.lower(), paper.id),
        )
        quota = quotas[year]
        if quota >= len(ordered):
            selected.extend(ordered)
            continue
        if quota == 1:
            selected.append(ordered[0])
            continue
        span = len(ordered) - 1
        selected.extend(
            ordered[round(index * span / (quota - 1))]
            for index in range(quota)
        )
    selected.sort(key=lambda paper: (paper.year, -paper.citations, paper.title.lower(), paper.id))
    return selected


def build_analytics_overview(
    dataset: LiteratureDataset,
    *,
    topic_id: int | None = None,
    from_year: int | None = None,
    scope: str = "current_user",
    dataset_revision: int = 0,
    library_revision: int = 0,
) -> dict[str, Any]:
    """Build all overview aggregates from one immutable user-library snapshot."""
    now = datetime.now(timezone.utc)
    shanghai = ZoneInfo("Asia/Shanghai")
    topics_by_id = dict(dataset.topics)
    full_papers = list(dataset.papers)
    papers = [
        paper
        for paper in full_papers
        if (topic_id is None or paper.topic_id == topic_id)
        and (from_year is None or (paper.year is not None and paper.year >= from_year))
    ]
    color_for = lambda paper: topics_by_id[paper.topic_id].color if paper.topic_id in topics_by_id else "#64748b"

    # Library growth uses insertion timestamps, deliberately separate from publication years.
    added_dates: Counter[str] = Counter()
    recent_30 = 0
    for paper in papers:
        value = paper.added_at
        if isinstance(value, datetime):
            aware = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
            added_dates[aware.astimezone(shanghai).date().isoformat()] += 1
            if aware >= now - timedelta(days=30):
                recent_30 += 1
    today = now.astimezone(shanghai).date()
    growth_counts = [(today - timedelta(days=offset)).isoformat() for offset in range(29, -1, -1)]
    before_window = sum(count for day, count in added_dates.items() if day < growth_counts[0])
    cumulative = before_window
    growth = []
    for day in growth_counts:
        added = added_dates.get(day, 0)
        cumulative += added
        growth.append({"date": day, "added": added, "cumulative": cumulative})

    topic_counts: Counter[int] = Counter(paper.topic_id for paper in papers)
    topic_citations: Counter[int] = Counter()
    for paper in papers:
        topic_citations[paper.topic_id] += paper.citations
    topic_rows = []
    for tid, topic in topics_by_id.items():
        count = topic_counts.get(tid, 0)
        if count == 0:
            continue
        topic_rows.append(
            {
                "id": tid,
                "name": topic.name,
                "color": topic.color,
                "paperCount": count,
                "share": round(count / max(1, len(papers)), 4),
                "citations": topic_citations.get(tid, 0),
                "avgCitations": round(topic_citations.get(tid, 0) / count, 1),
            }
        )
    topic_rows.sort(key=lambda item: (-item["paperCount"], -item["citations"], item["id"]))

    year_counts: Counter[int] = Counter(paper.year for paper in papers if paper.year is not None)
    year_rows = [{"year": year, "count": year_counts[year]} for year in sorted(year_counts)]

    # Topic x publication-year matrix for a compact research landscape heatmap.
    heat_years = sorted({paper.year for paper in papers if paper.year is not None})[-12:]
    heat_topics = [row for row in topic_rows]
    heatmap = []
    for row in heat_topics:
        values = []
        for year in heat_years:
            values.append(sum(1 for p in papers if p.topic_id == row["id"] and p.year == year))
        heatmap.append({"id": row["id"], "name": row["name"], "color": row["color"], "values": values})

    # 兼容中英文术语：以唯一论文覆盖数为主热度，关键词、标题和摘要只提供有界加分，
    # 加分上限小于一篇论文的基础分，确保覆盖论文更多的术语始终排在前面。
    term_counts: Counter[str] = Counter()
    term_keyword_counts: Counter[str] = Counter()
    term_title_counts: Counter[str] = Counter()
    term_abstract_counts: Counter[str] = Counter()
    term_topics: dict[str, Counter[str]] = defaultdict(Counter)
    paper_terms: list[set[str]] = []
    for paper in papers:
        keyword_terms: set[str] = set()
        title_terms: set[str] = set()
        abstract_terms: set[str] = set()
        for keyword in paper.keywords_list:
            term = " ".join(str(keyword).strip().lower().replace("_", " ").split())
            if _valid_term(term):
                keyword_terms.add(term)
        for token in tokenize(paper.title):
            if token.isascii() and token.isalpha() and len(token) >= 3 and token not in _GENERIC_TERMS:
                title_terms.add(token)
        for token in tokenize(paper.abstract):
            if token.isascii() and token.isalpha() and len(token) >= 4 and token not in _GENERIC_TERMS:
                abstract_terms.add(token)
        # 摘要词频仅用于增强已由关键词或标题命中的术语，避免 however、information 等泛词
        # 仅凭摘要频次进入研究热点词云。
        per_paper = keyword_terms | title_terms
        for term in per_paper:
            term_counts[term] += 1
            if term in keyword_terms:
                term_keyword_counts[term] += 1
            if term in title_terms:
                term_title_counts[term] += 1
            if term in abstract_terms:
                term_abstract_counts[term] += 1
            term_topics[term][paper.topic_name] += 1
        paper_terms.append(per_paper)
    term_scores = {
        term: count * 10.0 + min(
            9.0,
            term_keyword_counts[term] * 1.5
            + term_title_counts[term] * 0.8
            + term_abstract_counts[term] * 0.2,
        )
        for term, count in term_counts.items()
    }
    ranked_terms = sorted(term_scores, key=lambda term: (-term_scores[term], -term_counts[term], term))
    word_cloud = []
    for term in ranked_terms[:48]:
        dominant = term_topics[term].most_common(1)[0][0] if term_topics[term] else ""
        dominant_id = next((tid for tid, topic in topics_by_id.items() if topic.name == dominant), None)
        word_cloud.append(
            {
                "text": term,
                "score": round(term_scores[term], 2),
                "count": term_counts[term],
                "keywordCount": term_keyword_counts[term],
                "titleCount": term_title_counts[term],
                "abstractCount": term_abstract_counts[term],
                "topic": dominant,
                "color": topics_by_id[dominant_id].color if dominant_id in topics_by_id else "#64748b",
            }
        )

    # Keyword co-occurrence graph: keep the graph readable while retaining the strongest links.
    network_nodes = [entry["text"] for entry in word_cloud[:22]]
    allowed = set(network_nodes)
    pair_counts: Counter[tuple[str, str]] = Counter()
    for terms in paper_terms:
        chosen = sorted(terms & allowed)
        for left_index, left in enumerate(chosen):
            for right in chosen[left_index + 1 :]:
                pair_counts[(left, right)] += 1
    keyword_edges = [
        {"source": left, "target": right, "weight": weight}
        for (left, right), weight in pair_counts.most_common(54)
    ]
    connected = {edge["source"] for edge in keyword_edges} | {edge["target"] for edge in keyword_edges}
    keyword_nodes = [entry for entry in word_cloud[:22] if entry["text"] in connected]
    if not keyword_nodes and word_cloud:
        keyword_nodes = word_cloud[:12]

    # Authors, citation leaders, venues, metadata sources and acquisition channels.
    author_papers: dict[str, set[str]] = defaultdict(set)
    author_citations: Counter[str] = Counter()
    author_topics: dict[str, Counter[str]] = defaultdict(Counter)
    venue_counts: Counter[str] = Counter()
    venue_citations: Counter[str] = Counter()
    source_counts: Counter[str] = Counter()
    source_citations: Counter[str] = Counter()
    channel_counts: Counter[str] = Counter()
    query_counts: Counter[str] = Counter()
    paper_author_map: dict[str, list[str]] = {}
    for paper in papers:
        unique_authors = list(dict.fromkeys(name.strip() for name in paper.authors_list if name.strip()))
        paper_author_map[paper.id] = unique_authors
        for author in unique_authors:
            author_papers[author].add(paper.id)
            author_citations[author] += paper.citations
            author_topics[author][paper.topic_name] += 1
        venue = paper.venue.strip() or "未标注"
        venue_counts[venue] += 1
        venue_citations[venue] += paper.citations
        source = paper.source.strip() or "未标注"
        source_counts[source] += 1
        source_citations[source] += paper.citations
        channel = paper.added_via.strip() or "未记录"
        channel_counts[channel] += 1
        if paper.source_query.strip():
            query_counts[paper.source_query.strip()] += 1

    author_rows = []
    for author, ids in sorted(author_papers.items(), key=lambda item: (-len(item[1]), -author_citations[item[0]], item[0]))[:12]:
        author_rows.append(
            {
                "name": author,
                "papers": len(ids),
                "citations": author_citations[author],
                "primaryTopic": author_topics[author].most_common(1)[0][0] if author_topics[author] else "",
            }
        )
    top_author_names = {row["name"] for row in author_rows}
    collaboration_counts: Counter[tuple[str, str]] = Counter()
    for authors in paper_author_map.values():
        chosen = sorted({name for name in authors if name in top_author_names})
        for left_index, left in enumerate(chosen):
            for right in chosen[left_index + 1 :]:
                collaboration_counts[(left, right)] += 1
    coauthors = {
        "nodes": [{"id": row["name"], "label": row["name"], "weight": row["papers"], "citations": row["citations"]} for row in author_rows],
        "edges": [{"source": left, "target": right, "weight": weight} for (left, right), weight in collaboration_counts.most_common(40)],
    }

    venues = [
        {"name": name, "count": count, "citations": venue_citations[name]}
        for name, count in venue_counts.most_common(10)
    ]
    sources = [
        {"name": name, "count": count, "citations": source_citations[name]}
        for name, count in source_counts.most_common()
    ]
    channels = [
        {"name": name, "count": count}
        for name, count in channel_counts.most_common()
    ]
    query_contributions = [{"query": query, "count": count} for query, count in query_counts.most_common(8)]

    ranked_papers = sorted(papers, key=lambda p: (-p.citations, -(p.year or 0), p.title.lower()))
    top_papers = [_paper_ref(paper, color_for(paper), added_at=paper.added_at) for paper in ranked_papers[:8]]
    recent_papers = sorted(
        papers,
        key=lambda p: (p.added_at.timestamp() if isinstance(p.added_at, datetime) else 0, p.index),
        reverse=True,
    )[:8]
    scatter_papers = _stratified_year_sample(papers, limit=250)
    scatter = [
        {
            "id": paper.id,
            "title": paper.title,
            "year": paper.year,
            "citations": paper.citations,
            "topic": paper.topic_name,
            "color": color_for(paper),
            "authors": len(paper.authors_list),
        }
        for paper in scatter_papers
    ]

    quality_fields = (
        ("abstract", "摘要", lambda p: bool(p.abstract)),
        ("doi", "DOI", lambda p: bool(p.doi)),
        ("authors", "作者", lambda p: bool(p.authors_list)),
        ("year", "年份", lambda p: p.year is not None),
        ("venue", "期刊/会议", lambda p: bool(p.venue)),
        ("keywords", "关键词", lambda p: bool(p.keywords_list)),
        ("pdf", "开放获取 PDF", lambda p: bool(p.pdf_url)),
    )
    quality = []
    for key, label, predicate in quality_fields:
        present = sum(1 for paper in papers if predicate(paper))
        quality.append(
            {
                "key": key,
                "label": label,
                "present": present,
                "total": len(papers),
                "rate": round(present / len(papers), 4) if papers else 0.0,
            }
        )

    years = [paper.year for paper in papers if paper.year is not None]
    authors_all = set(author_papers)
    total_citations = sum(paper.citations for paper in papers)
    completeness = sum(item["rate"] for item in quality) / max(1, len(quality))
    all_topic_facets = []
    full_topic_counts = Counter(paper.topic_id for paper in full_papers)
    for tid, topic in topics_by_id.items():
        all_topic_facets.append({"id": tid, "name": topic.name, "color": topic.color, "count": full_topic_counts.get(tid, 0)})

    return {
        "scope": scope,
        "datasetRevision": int(dataset_revision),
        "libraryRevision": int(library_revision),
        "generatedAt": now.isoformat().replace("+00:00", "Z"),
        "appliedFilters": {"topicId": topic_id, "fromYear": from_year},
        "facets": {"topics": all_topic_facets, "yearMin": min(years) if years else None, "yearMax": max(years) if years else None},
        "kpis": {
            "papers": len(papers),
            "authors": len(authors_all),
            "topics": len(topic_rows),
            "citations": total_citations,
            "avgCitations": round(total_citations / len(papers), 1) if papers else 0.0,
            "recent30d": recent_30,
            "yearMin": min(years) if years else None,
            "yearMax": max(years) if years else None,
            "completeness": round(completeness, 4),
            "missingAbstracts": len(papers) - quality[0]["present"],
            "openAccess": quality[-1]["present"],
        },
        "topics": topic_rows,
        "years": year_rows,
        "growth": growth,
        "wordCloud": word_cloud,
        "keywordNetwork": {"nodes": keyword_nodes, "edges": keyword_edges},
        "heatmap": {"topics": heatmap, "years": heat_years},
        "authors": author_rows,
        "coauthorNetwork": coauthors,
        "venues": venues,
        "sources": sources,
        "channels": channels,
        "queryContributions": query_contributions,
        "topPapers": top_papers,
        "recentPapers": [_paper_ref(p, color_for(p), added_at=p.added_at) for p in recent_papers],
        "citationScatter": scatter,
        "quality": quality,
    }
