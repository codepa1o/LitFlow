from __future__ import annotations

import logging
import hashlib
import uuid
from collections import defaultdict
from typing import Any

from neo4j import GraphDatabase

from .config import Settings
from .dataset import LiteratureDataset, normalize_key

logger = logging.getLogger(__name__)

SOURCE = "python-service"
GRAPH_SCHEMA_VERSION = "2"


class GraphStore:
    def __init__(self, settings: Settings, dataset: LiteratureDataset) -> None:
        self.settings = settings
        self.dataset = dataset
        self.driver = None
        self.ready = False
        self.last_error = ""

    def connect_and_sync(self, force: bool = False) -> bool:
        if not self.settings.neo4j_enabled:
            self.ready = False
            return False
        try:
            driver = GraphDatabase.driver(
                self.settings.neo4j_uri,
                auth=(self.settings.neo4j_user, self.settings.neo4j_password),
                connection_timeout=5,
            )
            driver.verify_connectivity()
            self.driver = driver
            self._ensure_schema()
            self._sync_dataset(force=force)
            self.ready = True
            self.last_error = ""
            logger.info("Neo4j graph synchronized (%s papers)", len(self.dataset.papers))
            return True
        except Exception as exc:
            self.ready = False
            self.last_error = str(exc)
            logger.warning("Neo4j unavailable; falling back to local search: %s", exc)
            return False

    def close(self) -> None:
        if self.driver is not None:
            self.driver.close()
            self.driver = None
        self.ready = False

    def _ensure_schema(self) -> None:
        statements = (
            "CREATE CONSTRAINT literature_paper_id IF NOT EXISTS FOR (p:Paper) REQUIRE p.id IS UNIQUE",
            "CREATE CONSTRAINT literature_topic_id IF NOT EXISTS FOR (t:Topic) REQUIRE t.id IS UNIQUE",
            "CREATE CONSTRAINT literature_author_id IF NOT EXISTS FOR (a:Author) REQUIRE a.id IS UNIQUE",
            "CREATE CONSTRAINT literature_venue_id IF NOT EXISTS FOR (v:Venue) REQUIRE v.id IS UNIQUE",
            "CREATE INDEX literature_paper_year IF NOT EXISTS FOR (p:Paper) ON (p.year)",
            "CREATE INDEX literature_paper_title IF NOT EXISTS FOR (p:Paper) ON (p.title)",
            "CREATE INDEX literature_topic_name IF NOT EXISTS FOR (t:Topic) ON (t.name)",
        )
        with self.driver.session() as session:
            for statement in statements:
                session.run(statement).consume()

    def _sync_dataset(self, force: bool = False) -> None:
        fingerprint = (
            f"{self.dataset.dataset_fingerprint()}:schema-{GRAPH_SCHEMA_VERSION}"
        )
        expected_papers = len(self.dataset.papers)
        with self.driver.session() as session:
            meta = session.run(
                "MATCH (m:LiteratureMeta {key: 'dataset'}) "
                "RETURN m.fingerprint AS fingerprint, m.paperCount AS paperCount"
            ).single()
            current_count = session.run(
                "MATCH (p:Paper {literatureSource: $source}) RETURN count(p) AS count",
                source=SOURCE,
            ).single()["count"]
            if (
                not force
                and
                meta is not None
                and meta["fingerprint"] == fingerprint
                and int(meta["paperCount"] or 0) == expected_papers
                and int(current_count or 0) == expected_papers
            ):
                return

        topic_rows = [
            {
                "id": topic.id,
                "name": topic.name,
                "color": topic.color,
                "title": topic.title,
                "keywords": ", ".join(topic.keywords),
                "paperCount": topic.paper_count,
                "avgYear": topic.avg_year,
                "hotness": topic.hotness,
                "influence": topic.influence,
                "totalCitations": topic.total_citations,
            }
            for topic in self.dataset.topics.values()
        ]
        paper_rows = [
            {
                "id": paper.id,
                "title": paper.title,
                "abstract": paper.abstract,
                "authors": paper.authors,
                "citations": paper.citations,
                "source": paper.source,
                "url": paper.url,
                "year": paper.year,
                "venue": paper.venue,
                "keywords": paper.keywords,
                "topicId": paper.topic_id,
                "topicName": paper.topic_name,
                "doi": paper.doi,
                "publishedDate": f"{paper.year}-01-01" if paper.year else None,
                "fingerprint": fingerprint,
            }
            for paper in self.dataset.papers
        ]
        relation_rows = [
            {
                "paperId": paper.id,
                "topicId": paper.topic_id,
                "probability": paper.membership,
            }
            for paper in self.dataset.papers
            if paper.topic_id in self.dataset.topics
        ]
        author_names: dict[str, str] = {}
        author_edges: list[dict[str, str]] = []
        author_topics: dict[str, set[int]] = defaultdict(set)
        collaboration_weights: dict[tuple[str, str], int] = defaultdict(int)
        for paper in self.dataset.papers:
            paper_author_ids: list[str] = []
            for author in paper.authors_list:
                normalized = normalize_key(author)[:48]
                if not normalized:
                    normalized = hashlib.sha1(author.encode("utf-8")).hexdigest()[:12]
                author_id = f"a-{normalized}"
                author_names.setdefault(author_id, author)
                author_edges.append({"paperId": paper.id, "authorId": author_id})
                paper_author_ids.append(author_id)
                if paper.topic_id in self.dataset.topics:
                    author_topics[author_id].add(paper.topic_id)
            paper_author_ids = sorted(set(paper_author_ids))
            for left_index, left in enumerate(paper_author_ids):
                for right in paper_author_ids[left_index + 1 :]:
                    pair = (left, right)
                    collaboration_weights[pair] += 1
        author_rows = [{"id": author_id, "name": name} for author_id, name in author_names.items()]
        collaboration_rows = []
        for (left, right), weight in collaboration_weights.items():
            left_topics = author_topics.get(left, set())
            right_topics = author_topics.get(right, set())
            shared = left_topics & right_topics
            union = left_topics | right_topics
            collaboration_rows.append(
                {
                    "left": left,
                    "right": right,
                    "weight": weight,
                    "sharedTopics": ", ".join(
                        self.dataset.topics[topic_id].name
                        for topic_id in sorted(shared)
                        if topic_id in self.dataset.topics
                    ),
                    "topicSimilarity": round(
                        len(shared) / len(union) if union else 0.0,
                        4,
                    ),
                }
            )
        venue_names: dict[str, str] = {}
        venue_edges: list[dict[str, Any]] = []
        for paper in self.dataset.papers:
            venue_name = paper.venue or paper.source or "Unknown venue"
            venue_id = f"v-{hashlib.sha1(venue_name.lower().encode('utf-8')).hexdigest()[:12]}"
            venue_names.setdefault(venue_id, venue_name)
            venue_edges.append(
                {
                    "paperId": paper.id,
                    "venueId": venue_id,
                    "year": paper.year,
                    "publishedDate": f"{paper.year}-01-01" if paper.year else None,
                }
            )
        venue_rows = [
            {"id": venue_id, "name": name}
            for venue_id, name in venue_names.items()
        ]
        topic_edges: list[dict[str, Any]] = []
        for (left, right), similarity in self.dataset.topic_similarity.items():
            if similarity >= 0.5:
                topic_edges.append({"left": left, "right": right, "similarity": similarity})

        with self.driver.session() as session:
            sync_owner = uuid.uuid4().hex

            def write_all(tx):
                tx.run(
                    "MERGE (l:LitflowGraphLock {id: 'litflow-graph-sync'}) "
                    "SET l.owner = $owner, l.updatedAt = timestamp()",
                    owner=sync_owner,
                ).consume()
                tx.run(
                    "MATCH (n) WHERE n.literatureSource = $source DETACH DELETE n",
                    source=SOURCE,
                ).consume()
                tx.run(
                    "UNWIND $rows AS row "
                    "CREATE (t:Topic {id: row.id, literatureSource: $source}) "
                    "SET t.name = row.name, t.color = row.color, t.title = row.title, "
                    "    t.keywords = row.keywords, t.paperCount = row.paperCount, "
                    "    t.avgYear = row.avgYear, t.hotness = row.hotness, "
                    "    t.influence = row.influence, t.totalCitations = row.totalCitations",
                    rows=topic_rows,
                    source=SOURCE,
                ).consume()
                for batch in self.dataset.iter_batches(paper_rows, 120):
                    tx.run(
                        "UNWIND $rows AS row "
                        "CREATE (p:Paper {id: row.id, literatureSource: $source}) "
                        "SET p.title = row.title, p.abstract = row.abstract, "
                        "    p.authors = row.authors, p.citations = row.citations, "
                        "    p.source = row.source, p.url = row.url, p.year = row.year, "
                        "    p.venue = row.venue, p.keywords = row.keywords, "
                        "    p.topicId = row.topicId, p.topicName = row.topicName, "
                        "    p.doi = row.doi, p.publishedDate = row.publishedDate, "
                        "    p.datasetFingerprint = row.fingerprint",
                        rows=batch,
                        source=SOURCE,
                    ).consume()
                for batch in self.dataset.iter_batches(relation_rows, 200):
                    tx.run(
                        "UNWIND $rows AS row "
                        "MATCH (p:Paper {id: row.paperId, literatureSource: $source}) "
                        "MATCH (t:Topic {id: row.topicId, literatureSource: $source}) "
                        "CREATE (p)-[:BELONGS_TO {probability: row.probability}]->(t)",
                        rows=batch,
                        source=SOURCE,
                    ).consume()
                for batch in self.dataset.iter_batches(author_rows, 200):
                    tx.run(
                        "UNWIND $rows AS row "
                        "CREATE (a:Author {id: row.id, literatureSource: $source, name: row.name})",
                        rows=batch,
                        source=SOURCE,
                    ).consume()
                for batch in self.dataset.iter_batches(author_edges, 300):
                    tx.run(
                        "UNWIND $rows AS row "
                        "MATCH (p:Paper {id: row.paperId, literatureSource: $source}) "
                        "MATCH (a:Author {id: row.authorId, literatureSource: $source}) "
                        "CREATE (p)-[:AUTHORED_BY]->(a)",
                        rows=batch,
                        source=SOURCE,
                    ).consume()
                for batch in self.dataset.iter_batches(collaboration_rows, 300):
                    tx.run(
                        "UNWIND $rows AS row "
                        "MATCH (left:Author {id: row.left, literatureSource: $source}) "
                        "MATCH (right:Author {id: row.right, literatureSource: $source}) "
                        "CREATE (left)-[:RESEARCH_WITH {weight: row.weight, "
                        "    sharedTopics: row.sharedTopics, topicSimilarity: row.topicSimilarity}]->(right)",
                        rows=batch,
                        source=SOURCE,
                    ).consume()
                for batch in self.dataset.iter_batches(venue_rows, 200):
                    tx.run(
                        "UNWIND $rows AS row "
                        "CREATE (v:Venue {id: row.id, literatureSource: $source, name: row.name})",
                        rows=batch,
                        source=SOURCE,
                    ).consume()
                for batch in self.dataset.iter_batches(venue_edges, 300):
                    tx.run(
                        "UNWIND $rows AS row "
                        "MATCH (p:Paper {id: row.paperId, literatureSource: $source}) "
                        "MATCH (v:Venue {id: row.venueId, literatureSource: $source}) "
                        "CREATE (p)-[:PUBLISHED_IN {year: row.year, "
                        "    publishedDate: row.publishedDate}]->(v)",
                        rows=batch,
                        source=SOURCE,
                    ).consume()
                for batch in self.dataset.iter_batches(topic_edges, 50):
                    tx.run(
                        "UNWIND $rows AS row "
                        "MATCH (left:Topic {id: row.left, literatureSource: $source}) "
                        "MATCH (right:Topic {id: row.right, literatureSource: $source}) "
                        "CREATE (left)-[:RELATED_TO {similarity: row.similarity}]->(right)",
                        rows=batch,
                        source=SOURCE,
                    ).consume()
                tx.run(
                    "MERGE (m:LiteratureMeta {key: 'dataset'}) "
                    "SET m.fingerprint = $fingerprint, m.paperCount = $paperCount, "
                    "    m.source = $source",
                    fingerprint=fingerprint,
                    paperCount=expected_papers,
                    source=SOURCE,
                ).consume()

            session.execute_write(write_all)

    def stats(self) -> dict[str, int]:
        if not self.ready or self.driver is None:
            return {"papers": 0, "topics": 0, "authors": 0, "venues": 0, "relations": 0}
        with self.driver.session() as session:
            papers = session.run(
                "MATCH (p:Paper {literatureSource: $source}) RETURN count(p) AS count",
                source=SOURCE,
            ).single()["count"]
            topics = session.run(
                "MATCH (t:Topic {literatureSource: $source}) RETURN count(t) AS count",
                source=SOURCE,
            ).single()["count"]
            authors = session.run(
                "MATCH (a:Author {literatureSource: $source}) RETURN count(a) AS count",
                source=SOURCE,
            ).single()["count"]
            venues = session.run(
                "MATCH (v:Venue {literatureSource: $source}) RETURN count(v) AS count",
                source=SOURCE,
            ).single()["count"]
            relations = session.run(
                "MATCH (a)-[r]->(b) "
                "WHERE a.literatureSource = $source AND b.literatureSource = $source "
                "RETURN count(r) AS count",
                source=SOURCE,
            ).single()["count"]
        return {
            "papers": int(papers),
            "topics": int(topics),
            "authors": int(authors),
            "venues": int(venues),
            "relations": int(relations),
        }

    def search_keyword(self, query: str, limit: int = 10) -> dict[str, Any]:
        if not self.ready or self.driver is None:
            raise RuntimeError("Neo4j graph is not ready")
        lower = query.strip().lower()
        if not lower:
            return {"query": "", "topics": [], "source": "neo4j"}
        cypher = """
        MATCH (p:Paper)-[r:BELONGS_TO]->(t:Topic)
        WHERE p.literatureSource = $source
          AND (
            toLower(t.name) CONTAINS $kw
            OR toLower(p.title) CONTAINS $kw
            OR toLower(coalesce(p.abstract, '')) CONTAINS $kw
            OR toLower(coalesce(p.keywords, '')) CONTAINS $kw
            OR toLower(coalesce(p.authors, '')) CONTAINS $kw
          )
        WITH t, p, r
        ORDER BY r.probability DESC, coalesce(p.citations, 0) DESC,
                 coalesce(p.year, 0) DESC, toLower(p.title)
        WITH t, collect({
          id: p.id,
          title: p.title,
          year: p.year,
          citations: coalesce(p.citations, 0),
          venue: coalesce(p.venue, ''),
          source: coalesce(p.source, ''),
          url: coalesce(p.url, ''),
          keywords: coalesce(p.keywords, ''),
          topicId: coalesce(p.topicId, t.id),
          topicName: coalesce(p.topicName, t.name),
          membershipStrength: coalesce(r.probability, 0.0)
        })[0..$limit] AS papers,
        count(p) AS total
        RETURN t.id AS topicId, t.name AS topicName,
               coalesce(t.hotness, 0.0) AS topicHotness,
               coalesce(t.influence, 0.0) AS topicInfluence,
               total, papers
        ORDER BY topicHotness DESC, topicInfluence DESC, topicId ASC
        LIMIT 20
        """
        with self.driver.session() as session:
            result = session.run(
                cypher,
                source=SOURCE,
                kw=lower,
                limit=max(1, min(limit, 50)),
            )
            topics = []
            for record in result:
                topic_id = int(record["topicId"])
                topic = self.dataset.topics.get(topic_id)
                papers = []
                for item in record["papers"]:
                    paper = dict(item)
                    paper.setdefault("topicColor", topic.color if topic else "#888888")
                    paper["abstract"] = ""
                    papers.append(paper)
                topics.append(
                    {
                        "topicId": topic_id,
                        "topicName": record["topicName"],
                        "topicHotness": float(record["topicHotness"] or 0.0),
                        "topicInfluence": float(record["topicInfluence"] or 0.0),
                        "topicColor": topic.color if topic else "#888888",
                        "total": int(record["total"] or 0),
                        "papers": papers,
                    }
                )
        return {"query": query.strip(), "topics": topics, "source": "neo4j"}
