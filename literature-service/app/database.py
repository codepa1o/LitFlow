from __future__ import annotations

import hashlib
import json
import logging
import uuid
from datetime import datetime
from typing import Any

from .dataset import TOPIC_SPECS, LiteratureDataset, normalize_key

logger = logging.getLogger(__name__)


def make_title_hash(title: str) -> str:
    return hashlib.sha256(normalize_key(title).encode("utf-8")).hexdigest()


def make_dedup_key(title: str, year: int | None, doi: str | None) -> str:
    normalized_doi = (doi or "").strip().lower()
    if normalized_doi:
        return f"doi:{normalized_doi}"
    return f"title:{make_title_hash(title)}:{year or ''}"


def make_content_hash(title: str, abstract: str, authors: str, year: int | None) -> str:
    payload = "|".join(
        [
            normalize_key(title),
            normalize_key(abstract),
            normalize_key(authors),
            str(year or ""),
        ]
    )
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


class LiteratureRepository:
    """PostgreSQL persistence for papers, topics, derived evolution and ingest jobs."""

    def __init__(self, database_url: str) -> None:
        self.database_url = database_url.strip()
        self.available = False
        self.last_error = ""

    def connect(self):
        import psycopg

        return psycopg.connect(self.database_url, connect_timeout=3)

    def ensure_schema(self) -> bool:
        if not self.database_url:
            self.available = False
            return False
        statements = (
            """
            CREATE TABLE IF NOT EXISTS literature_papers (
                id TEXT PRIMARY KEY,
                dedup_key TEXT NOT NULL UNIQUE,
                doi TEXT NOT NULL DEFAULT '',
                title TEXT NOT NULL,
                title_hash TEXT NOT NULL,
                abstract TEXT NOT NULL DEFAULT '',
                authors TEXT NOT NULL DEFAULT '',
                authors_json JSONB NOT NULL DEFAULT '[]'::jsonb,
                citations INTEGER NOT NULL DEFAULT 0,
                source TEXT NOT NULL DEFAULT '',
                url TEXT NOT NULL DEFAULT '',
                year INTEGER,
                keywords TEXT NOT NULL DEFAULT '',
                keywords_json JSONB NOT NULL DEFAULT '[]'::jsonb,
                venue TEXT NOT NULL DEFAULT '',
                affiliation TEXT NOT NULL DEFAULT '',
                author_relation_notes TEXT NOT NULL DEFAULT '',
                subdomain TEXT NOT NULL DEFAULT '',
                content_hash TEXT NOT NULL DEFAULT '',
                raw_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_literature_papers_year ON literature_papers (year)",
            "CREATE INDEX IF NOT EXISTS idx_literature_papers_source ON literature_papers (source)",
            "CREATE INDEX IF NOT EXISTS idx_literature_papers_title_hash ON literature_papers (title_hash)",
            """
            CREATE TABLE IF NOT EXISTS literature_topics (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                color TEXT NOT NULL,
                title TEXT NOT NULL,
                keywords JSONB NOT NULL DEFAULT '[]'::jsonb,
                paper_count INTEGER NOT NULL DEFAULT 0,
                avg_year DOUBLE PRECISION NOT NULL DEFAULT 0,
                total_citations INTEGER NOT NULL DEFAULT 0,
                hotness DOUBLE PRECISION NOT NULL DEFAULT 0,
                influence DOUBLE PRECISION NOT NULL DEFAULT 0
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS literature_paper_topics (
                paper_id TEXT PRIMARY KEY REFERENCES literature_papers(id) ON DELETE CASCADE,
                topic_id INTEGER NOT NULL REFERENCES literature_topics(id),
                probability DOUBLE PRECISION NOT NULL DEFAULT 1.0
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_literature_paper_topics_topic ON literature_paper_topics (topic_id)",
            """
            CREATE TABLE IF NOT EXISTS literature_topic_evolution (
                year INTEGER NOT NULL,
                topic_id INTEGER NOT NULL REFERENCES literature_topics(id),
                value DOUBLE PRECISION NOT NULL,
                PRIMARY KEY (year, topic_id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS literature_ingest_runs (
                id TEXT PRIMARY KEY,
                kind TEXT NOT NULL DEFAULT 'ingest',
                trigger TEXT NOT NULL DEFAULT 'manual',
                status TEXT NOT NULL DEFAULT 'queued',
                sources JSONB NOT NULL DEFAULT '[]'::jsonb,
                queries JSONB NOT NULL DEFAULT '[]'::jsonb,
                params JSONB NOT NULL DEFAULT '{}'::jsonb,
                fetched INTEGER NOT NULL DEFAULT 0,
                inserted INTEGER NOT NULL DEFAULT 0,
                updated INTEGER NOT NULL DEFAULT 0,
                skipped INTEGER NOT NULL DEFAULT 0,
                error TEXT NOT NULL DEFAULT '',
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                started_at TIMESTAMPTZ,
                finished_at TIMESTAMPTZ
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_literature_ingest_runs_status_created "
            "ON literature_ingest_runs (status, created_at)",
            """
            CREATE TABLE IF NOT EXISTS literature_source_state (
                source TEXT PRIMARY KEY,
                last_status TEXT NOT NULL DEFAULT '',
                last_error TEXT NOT NULL DEFAULT '',
                last_synced_at TIMESTAMPTZ,
                metadata JSONB NOT NULL DEFAULT '{}'::jsonb
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS literature_meta (
                key TEXT PRIMARY KEY,
                value JSONB NOT NULL,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """,
        )
        try:
            with self.connect() as connection, connection.cursor() as cursor:
                for statement in statements:
                    cursor.execute(statement)
                for topic_id, name, color in TOPIC_SPECS:
                    cursor.execute(
                        """
                        INSERT INTO literature_topics (id, name, color, title)
                        VALUES (%s, %s, %s, %s)
                        ON CONFLICT (id) DO UPDATE
                        SET name = EXCLUDED.name, color = EXCLUDED.color, title = EXCLUDED.title
                        """,
                        (topic_id, name, color, name),
                    )
            self.available = True
            self.last_error = ""
            return True
        except Exception as exc:
            self.available = False
            self.last_error = str(exc)
            logger.warning("Postgres repository unavailable: %s", exc)
            return False

    def count_papers(self) -> int:
        if not self.available:
            return 0
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) FROM literature_papers")
            return int(cursor.fetchone()[0])

    def seed_from_dataset(self, dataset: LiteratureDataset) -> None:
        from psycopg.types.json import Jsonb

        if not self.available:
            return
        with self.connect() as connection, connection.cursor() as cursor:
            for topic in dataset.topics.values():
                cursor.execute(
                    """
                    UPDATE literature_topics
                    SET keywords = %s, paper_count = %s, avg_year = %s,
                        total_citations = %s, hotness = %s, influence = %s
                    WHERE id = %s
                    """,
                    (
                        Jsonb(topic.keywords),
                        topic.paper_count,
                        topic.avg_year,
                        topic.total_citations,
                        topic.hotness,
                        topic.influence,
                        topic.id,
                    ),
                )
            used_keys: set[str] = set()
            for paper in dataset.papers:
                base_key = make_dedup_key(paper.title, paper.year, "")
                dedup_key = base_key
                if dedup_key in used_keys:
                    dedup_key = f"{base_key}:seed:{paper.id}"
                used_keys.add(dedup_key)
                cursor.execute(
                    """
                    INSERT INTO literature_papers
                        (id, dedup_key, doi, title, title_hash, abstract, authors, authors_json,
                         citations, source, url, year, keywords, keywords_json, venue,
                         affiliation, author_relation_notes, subdomain, content_hash, raw_payload)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                            %s, %s, %s, %s)
                    ON CONFLICT (dedup_key) DO UPDATE
                    SET title = EXCLUDED.title
                    RETURNING id
                    """,
                    (
                        paper.id,
                        dedup_key,
                        paper.doi,
                        paper.title,
                        make_title_hash(paper.title),
                        paper.abstract,
                        paper.authors,
                        Jsonb(paper.authors_list),
                        paper.citations,
                        paper.source,
                        paper.url,
                        paper.year,
                        paper.keywords,
                        Jsonb(paper.keywords_list),
                        paper.venue,
                        paper.affiliation,
                        paper.author_relation_notes,
                        paper.subdomain,
                        make_content_hash(
                            paper.title,
                            paper.abstract,
                            paper.authors,
                            paper.year,
                        ),
                        Jsonb(
                            {
                                "title": paper.title,
                                "abstract": paper.abstract,
                                "authors": paper.authors,
                                "citations": paper.citations,
                                "source": paper.source,
                                "url": paper.url,
                                "year": paper.year,
                                "keywords": paper.keywords,
                                "venue": paper.venue,
                                "affiliationText": paper.affiliation,
                                "subdomain": paper.subdomain,
                                "doi": paper.doi,
                            }
                        ),
                    ),
                )
                stored_id = cursor.fetchone()[0]
                if paper.topic_id in dataset.topics:
                    cursor.execute(
                        """
                        INSERT INTO literature_paper_topics (paper_id, topic_id, probability)
                        VALUES (%s, %s, %s)
                        ON CONFLICT (paper_id) DO UPDATE
                        SET topic_id = EXCLUDED.topic_id, probability = EXCLUDED.probability
                        """,
                        (stored_id, paper.topic_id, paper.membership),
                    )
            self._replace_evolution_in_cursor(cursor, dataset.evolution)
            cursor.execute(
                """
                INSERT INTO literature_meta (key, value)
                VALUES ('dataset_revision', '1'::jsonb)
                ON CONFLICT (key) DO NOTHING
                """
            )

    def load_snapshot(self) -> dict[str, Any]:
        if not self.available:
            raise RuntimeError("PostgreSQL repository is not available")
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT p.id, p.title, p.abstract, p.authors, p.citations, p.source,
                       p.url, p.year, p.keywords, p.venue, p.affiliation,
                       p.author_relation_notes, p.subdomain, p.doi,
                       t.topic_id, t.probability
                FROM literature_papers p
                LEFT JOIN literature_paper_topics t ON t.paper_id = p.id
                ORDER BY p.created_at, p.id
                """
            )
            papers: list[dict[str, Any]] = []
            for row in cursor.fetchall():
                papers.append(
                    {
                        "id": row[0],
                        "title": row[1],
                        "abstract": row[2],
                        "authors": row[3],
                        "citations": row[4],
                        "source": row[5],
                        "url": row[6],
                        "year": row[7],
                        "keywords": row[8],
                        "venue": row[9],
                        "affiliationText": row[10],
                        "authorRelationNotes": row[11],
                        "subdomain": row[12],
                        "doi": row[13],
                        "topicId": row[14],
                        "membership": row[15],
                    }
                )
            cursor.execute(
                """
                SELECT e.year, e.topic_id, e.value, t.name, t.color
                FROM literature_topic_evolution e
                JOIN literature_topics t ON t.id = e.topic_id
                ORDER BY e.year, e.topic_id
                """
            )
            evolution_rows = cursor.fetchall()
        evolution: dict[str, Any] | None = None
        if evolution_rows:
            years = sorted({int(row[0]) for row in evolution_rows})
            by_topic: dict[int, dict[int, float]] = {}
            names: dict[int, str] = {}
            colors: dict[int, str] = {}
            for year, topic_id, value, name, color in evolution_rows:
                by_topic.setdefault(int(topic_id), {})[int(year)] = float(value)
                names[int(topic_id)] = name
                colors[int(topic_id)] = color
            evolution = {
                "years": years,
                "series": [
                    {
                        "topicId": topic_id,
                        "name": names.get(topic_id, f"主题 {topic_id}"),
                        "color": colors.get(topic_id, "#888888"),
                        "values": [by_topic[topic_id].get(year, 0.0) for year in years],
                    }
                    for topic_id in sorted(by_topic)
                ],
            }
        return {"papers": papers, "evolution": evolution}

    def upsert_papers(self, papers: list[dict[str, Any]]) -> dict[str, int]:
        from psycopg.types.json import Jsonb

        if not self.available:
            raise RuntimeError("PostgreSQL repository is not available")
        inserted = 0
        updated = 0
        skipped = 0
        with self.connect() as connection, connection.cursor() as cursor:
            for paper in papers:
                title = str(paper.get("title") or "").strip()
                if not title:
                    skipped += 1
                    continue
                dedup_key = str(paper.get("dedup_key") or make_dedup_key(
                    title,
                    paper.get("year"),
                    paper.get("doi"),
                ))
                paper_id = str(
                    paper.get("id")
                    or "p-" + hashlib.sha1(dedup_key.encode("utf-8")).hexdigest()[:12]
                )
                cursor.execute(
                    """
                    INSERT INTO literature_papers
                        (id, dedup_key, doi, title, title_hash, abstract, authors, authors_json,
                         citations, source, url, year, keywords, keywords_json, venue,
                         affiliation, author_relation_notes, subdomain, content_hash, raw_payload)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                            %s, %s, %s, %s)
                    ON CONFLICT (dedup_key) DO UPDATE SET
                        doi = EXCLUDED.doi,
                        title = EXCLUDED.title,
                        title_hash = EXCLUDED.title_hash,
                        abstract = EXCLUDED.abstract,
                        authors = EXCLUDED.authors,
                        authors_json = EXCLUDED.authors_json,
                        citations = EXCLUDED.citations,
                        source = EXCLUDED.source,
                        url = EXCLUDED.url,
                        year = EXCLUDED.year,
                        keywords = EXCLUDED.keywords,
                        keywords_json = EXCLUDED.keywords_json,
                        venue = EXCLUDED.venue,
                        affiliation = EXCLUDED.affiliation,
                        author_relation_notes = EXCLUDED.author_relation_notes,
                        subdomain = EXCLUDED.subdomain,
                        content_hash = EXCLUDED.content_hash,
                        raw_payload = EXCLUDED.raw_payload,
                        updated_at = NOW()
                    RETURNING id, (xmax = 0) AS inserted
                    """,
                    (
                        paper_id,
                        dedup_key,
                        str(paper.get("doi") or ""),
                        title,
                        make_title_hash(title),
                        str(paper.get("abstract") or ""),
                        str(paper.get("authors") or ""),
                        Jsonb(paper.get("authors_json") or []),
                        int(paper.get("citations") or 0),
                        str(paper.get("source") or ""),
                        str(paper.get("url") or ""),
                        paper.get("year"),
                        str(paper.get("keywords") or ""),
                        Jsonb(paper.get("keywords_json") or []),
                        str(paper.get("venue") or ""),
                        str(paper.get("affiliation") or ""),
                        str(paper.get("author_relation_notes") or ""),
                        str(paper.get("subdomain") or ""),
                        str(paper.get("content_hash") or ""),
                        Jsonb(paper.get("raw_payload") or {}),
                    ),
                )
                stored_id, was_inserted = cursor.fetchone()
                if was_inserted:
                    inserted += 1
                else:
                    updated += 1
                topic_id = paper.get("topic_id")
                if topic_id is not None:
                    cursor.execute(
                        """
                        INSERT INTO literature_paper_topics (paper_id, topic_id, probability)
                        VALUES (%s, %s, %s)
                        ON CONFLICT (paper_id) DO UPDATE
                        SET topic_id = EXCLUDED.topic_id, probability = EXCLUDED.probability
                        """,
                        (
                            stored_id,
                            int(topic_id),
                            float(paper.get("membership") or 0.0),
                        ),
                    )
        return {"inserted": inserted, "updated": updated, "skipped": skipped}

    def update_topics_and_evolution(self, dataset: LiteratureDataset) -> None:
        from psycopg.types.json import Jsonb

        if not self.available:
            return
        with self.connect() as connection, connection.cursor() as cursor:
            for topic in dataset.topics.values():
                cursor.execute(
                    """
                    UPDATE literature_topics
                    SET keywords = %s, paper_count = %s, avg_year = %s,
                        total_citations = %s, hotness = %s, influence = %s
                    WHERE id = %s
                    """,
                    (
                        Jsonb(topic.keywords),
                        topic.paper_count,
                        topic.avg_year,
                        topic.total_citations,
                        topic.hotness,
                        topic.influence,
                        topic.id,
                    ),
                )
            self._replace_evolution_in_cursor(cursor, dataset.evolution)

    def _replace_evolution_in_cursor(self, cursor, evolution: dict[str, Any]) -> None:
        cursor.execute("DELETE FROM literature_topic_evolution")
        years = [int(year) for year in evolution.get("years", [])]
        rows: list[tuple[int, int, float]] = []
        for series in evolution.get("series", []):
            values = series.get("values", [])
            topic_id = int(series["topicId"])
            for year, value in zip(years, values, strict=False):
                rows.append((year, topic_id, float(value)))
        if rows:
            cursor.executemany(
                """
                INSERT INTO literature_topic_evolution (year, topic_id, value)
                VALUES (%s, %s, %s)
                ON CONFLICT (year, topic_id) DO UPDATE SET value = EXCLUDED.value
                """,
                rows,
            )

    def bump_revision(self) -> int:
        if not self.available:
            return 0
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO literature_meta (key, value)
                VALUES ('dataset_revision', '1'::jsonb)
                ON CONFLICT (key) DO UPDATE SET
                    value = to_jsonb(
                        COALESCE((literature_meta.value #>> '{}')::bigint, 0) + 1
                    ),
                    updated_at = NOW()
                RETURNING (value #>> '{}')::bigint
                """
            )
            return int(cursor.fetchone()[0])

    def get_revision(self) -> int:
        if not self.available:
            return 0
        try:
            with self.connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    "SELECT (value #>> '{}')::bigint FROM literature_meta "
                    "WHERE key = 'dataset_revision'"
                )
                row = cursor.fetchone()
            return int(row[0]) if row and row[0] is not None else 0
        except Exception as exc:
            logger.warning("Failed to read dataset revision: %s", exc)
            return 0

    def enqueue_run(
        self,
        *,
        kind: str = "ingest",
        trigger: str = "manual",
        sources: list[str] | None = None,
        queries: list[str] | None = None,
        params: dict[str, Any] | None = None,
    ) -> str:
        from psycopg.types.json import Jsonb

        if not self.available:
            raise RuntimeError("PostgreSQL repository is not available")
        run_id = uuid.uuid4().hex
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO literature_ingest_runs
                    (id, kind, trigger, status, sources, queries, params)
                VALUES (%s, %s, %s, 'queued', %s, %s, %s)
                """,
                (
                    run_id,
                    kind,
                    trigger,
                    Jsonb(sources or []),
                    Jsonb(queries or []),
                    Jsonb(params or {}),
                ),
            )
        return run_id

    def _run_from_row(self, row: tuple[Any, ...]) -> dict[str, Any]:
        return {
            "id": row[0],
            "kind": row[1],
            "trigger": row[2],
            "status": row[3],
            "sources": row[4] or [],
            "queries": row[5] or [],
            "params": row[6] or {},
            "fetched": row[7],
            "inserted": row[8],
            "updated": row[9],
            "skipped": row[10],
            "error": row[11],
            "createdAt": _iso(row[12]),
            "startedAt": _iso(row[13]),
            "finishedAt": _iso(row[14]),
        }

    _RUN_COLUMNS = (
        "id, kind, trigger, status, sources, queries, params, fetched, inserted, "
        "updated, skipped, error, created_at, started_at, finished_at"
    )

    def list_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        if not self.available:
            return []
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                f"SELECT {self._RUN_COLUMNS} FROM literature_ingest_runs "
                "ORDER BY created_at DESC LIMIT %s",
                (max(1, min(limit, 100)),),
            )
            return [self._run_from_row(row) for row in cursor.fetchall()]

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        if not self.available:
            return None
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                f"SELECT {self._RUN_COLUMNS} FROM literature_ingest_runs WHERE id = %s",
                (run_id,),
            )
            row = cursor.fetchone()
        return self._run_from_row(row) if row else None

    def claim_next_queued_run(self) -> dict[str, Any] | None:
        if not self.available:
            return None
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                f"""
                WITH next_run AS (
                    SELECT id FROM literature_ingest_runs
                    WHERE status = 'queued'
                    ORDER BY created_at
                    LIMIT 1
                    FOR UPDATE SKIP LOCKED
                )
                UPDATE literature_ingest_runs r
                SET status = 'running', started_at = NOW()
                FROM next_run
                WHERE r.id = next_run.id
                RETURNING r.id, r.kind, r.trigger, r.status, r.sources, r.queries,
                          r.params, r.fetched, r.inserted, r.updated, r.skipped,
                          r.error, r.created_at, r.started_at, r.finished_at
                """
            )
            row = cursor.fetchone()
        return self._run_from_row(row) if row else None

    def update_run(self, run_id: str, **fields: Any) -> None:
        allowed = {
            "status",
            "fetched",
            "inserted",
            "updated",
            "skipped",
            "error",
            "finished_at",
        }
        updates = {key: value for key, value in fields.items() if key in allowed}
        if not updates:
            return
        assignments = ", ".join(
            f"finished_at = NOW()" if key == "finished_at" else f"{key} = %s"
            for key in updates
        )
        values = [value for key, value in updates.items() if key != "finished_at"]
        values.append(run_id)
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                f"UPDATE literature_ingest_runs SET {assignments} WHERE id = %s",
                values,
            )

    def has_scheduled_run_today(self) -> bool:
        if not self.available:
            return False
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT 1 FROM literature_ingest_runs "
                "WHERE trigger = 'schedule' "
                "AND (created_at AT TIME ZONE 'Asia/Shanghai')::date = "
                "    (NOW() AT TIME ZONE 'Asia/Shanghai')::date LIMIT 1"
            )
            return cursor.fetchone() is not None

    def requeue_stale_runs(self, max_age_minutes: int = 30) -> int:
        """Return jobs left in running state by a crashed worker to the queue."""

        if not self.available:
            return 0
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE literature_ingest_runs
                SET status = 'queued',
                    started_at = NULL,
                    error = CASE
                        WHEN error = '' THEN 'worker interrupted; job requeued'
                        ELSE error || '; worker interrupted; job requeued'
                    END
                WHERE status = 'running'
                  AND started_at < NOW() - make_interval(mins => %s)
                RETURNING id
                """,
                (max(1, int(max_age_minutes)),),
            )
            return len(cursor.fetchall())

    def set_source_state(
        self,
        source: str,
        *,
        status: str,
        error: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> None:
        from psycopg.types.json import Jsonb

        if not self.available:
            return
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO literature_source_state
                    (source, last_status, last_error, last_synced_at, metadata)
                VALUES (%s, %s, %s, NOW(), %s)
                ON CONFLICT (source) DO UPDATE SET
                    last_status = EXCLUDED.last_status,
                    last_error = EXCLUDED.last_error,
                    last_synced_at = NOW(),
                    metadata = EXCLUDED.metadata
                """,
                (source, status, error, Jsonb(metadata or {})),
            )

    def list_source_states(self) -> list[dict[str, Any]]:
        if not self.available:
            return []
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT source, last_status, last_error, last_synced_at, metadata "
                "FROM literature_source_state ORDER BY source"
            )
            rows = cursor.fetchall()
        return [
            {
                "source": row[0],
                "status": row[1],
                "error": row[2],
                "lastSyncedAt": _iso(row[3]),
                "metadata": row[4] or {},
            }
            for row in rows
        ]
