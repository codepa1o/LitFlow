from app.analytics import build_analytics_overview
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
