from types import SimpleNamespace

from app.analytics import _stratified_year_sample, build_analytics_overview
from app.config import get_settings
from app.dataset import LiteratureDataset


def test_analytics_overview_matches_dataset() -> None:
    dataset = LiteratureDataset(get_settings())
    result = build_analytics_overview(dataset, dataset_revision=7, library_revision=3)
    assert result["scope"] == "current_user"
    assert result["datasetRevision"] == 7
    assert result["libraryRevision"] == 3
    assert result["kpis"]["papers"] == len(dataset.papers)
    assert result["kpis"]["citations"] == sum(p.citations for p in dataset.papers)
    assert sum(t["paperCount"] for t in result["topics"]) == len(dataset.papers)
    assert sum(y["count"] for y in result["years"]) == sum(1 for p in dataset.papers if p.year is not None)
    assert len(result["quality"]) == 7
    assert result["wordCloud"]
    assert all(not t["text"].isdigit() for t in result["wordCloud"])
    assert all("computer science" != t["text"] for t in result["wordCloud"])


def test_analytics_filters_are_scoped() -> None:
    dataset = LiteratureDataset(get_settings())
    topic = next(t for t in dataset.topics.values() if t.paper_count > 0)
    result = build_analytics_overview(dataset, topic_id=topic.id, from_year=2024)
    assert result["appliedFilters"] == {"topicId": topic.id, "fromYear": 2024}
    assert result["kpis"]["papers"] == sum(1 for p in dataset.papers if p.topic_id == topic.id and p.year is not None and p.year >= 2024)
    assert all(row["id"] == topic.id for row in result["topics"])
    assert len(result["facets"]["topics"]) == len(dataset.topics)


def test_analytics_reports_public_scope_and_revision() -> None:
    dataset = LiteratureDataset(get_settings())
    result = build_analytics_overview(
        dataset,
        scope="public",
        dataset_revision=12,
        library_revision=12,
    )
    assert result["scope"] == "public"
    assert result["datasetRevision"] == 12
    assert result["libraryRevision"] == 12


def test_scatter_sampling_preserves_every_publication_year() -> None:
    distribution = {
        2016: 1,
        2017: 3,
        2018: 2,
        2019: 9,
        2020: 259,
        2021: 14,
        2022: 10,
        2023: 16,
        2024: 18,
        2025: 30,
        2026: 880,
    }
    papers = [
        SimpleNamespace(
            id=f"p-{year}-{index}",
            year=year,
            citations=(count - index) * 3,
            title=f"Paper {year} {index}",
        )
        for year, count in distribution.items()
        for index in range(count)
    ]

    sampled = _stratified_year_sample(papers, limit=250)
    by_year: dict[int, int] = {}
    for paper in sampled:
        by_year[paper.year] = by_year.get(paper.year, 0) + 1

    assert len(sampled) == 250
    assert set(by_year) == set(distribution)
    assert all(count >= 1 for count in by_year.values())
    assert by_year[2026] > by_year[2020] > by_year[2025]
    assert sampled == _stratified_year_sample(papers, limit=250)
    assert any(paper.id == "p-2016-0" for paper in sampled)


def test_word_cloud_uses_unique_paper_count_as_primary_weight() -> None:
    dataset = LiteratureDataset(get_settings())
    cloud = build_analytics_overview(dataset)["wordCloud"]
    assert cloud
    counts = [entry["count"] for entry in cloud]
    assert counts == sorted(counts, reverse=True)
    for entry in cloud:
        assert entry["keywordCount"] <= entry["count"]
        assert entry["titleCount"] <= entry["count"]
        assert entry["abstractCount"] <= entry["count"]
        assert entry["count"] * 10 <= entry["score"] <= entry["count"] * 10 + 9
        assert "crossref" not in entry["text"]
