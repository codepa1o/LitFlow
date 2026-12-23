from __future__ import annotations

import hashlib
import json
import logging
import uuid
from datetime import datetime
from typing import Any

from .dataset import TOPIC_SPECS, LiteratureDataset, normalize_key
from .schema_comments import CORE_SCHEMA_TABLES, apply_schema_comments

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
                pdf_url TEXT NOT NULL DEFAULT '',
                year INTEGER,
                keywords TEXT NOT NULL DEFAULT '',
                keywords_json JSONB NOT NULL DEFAULT '[]'::jsonb,
                venue TEXT NOT NULL DEFAULT '',
                affiliation TEXT NOT NULL DEFAULT '',
                author_relation_notes TEXT NOT NULL DEFAULT '',
                subdomain TEXT NOT NULL DEFAULT '',
                content_hash TEXT NOT NULL DEFAULT '',
                raw_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
                public_pool BOOLEAN NOT NULL DEFAULT FALSE,
                public_at TIMESTAMPTZ,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_literature_papers_year ON literature_papers (year)",
            "CREATE INDEX IF NOT EXISTS idx_literature_papers_source ON literature_papers (source)",
            "CREATE INDEX IF NOT EXISTS idx_literature_papers_title_hash ON literature_papers (title_hash)",
            "ALTER TABLE literature_papers ADD COLUMN IF NOT EXISTS pdf_url TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE literature_papers ADD COLUMN IF NOT EXISTS public_pool BOOLEAN NOT NULL DEFAULT FALSE",
            "ALTER TABLE literature_papers ADD COLUMN IF NOT EXISTS public_at TIMESTAMPTZ",
            "CREATE INDEX IF NOT EXISTS idx_literature_papers_public_pool "
            "ON literature_papers (public_pool, public_at DESC)",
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
            """
            CREATE TABLE IF NOT EXISTS literature_user_papers (
                user_id TEXT NOT NULL,
                paper_id TEXT NOT NULL REFERENCES literature_papers(id) ON DELETE RESTRICT,
                added_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                last_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                added_via TEXT NOT NULL DEFAULT 'import',
                source_query TEXT NOT NULL DEFAULT '',
                source_thread_id TEXT NOT NULL DEFAULT '',
                source_run_id TEXT NOT NULL DEFAULT '',
                PRIMARY KEY (user_id, paper_id)
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_literature_user_papers_user_added "
            "ON literature_user_papers (user_id, added_at DESC)",
            "CREATE INDEX IF NOT EXISTS idx_literature_user_papers_paper "
            "ON literature_user_papers (paper_id)",
            """
            CREATE TABLE IF NOT EXISTS literature_user_libraries (
                user_id TEXT PRIMARY KEY,
                revision BIGINT NOT NULL DEFAULT 0,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS literature_user_paper_state (
                user_id TEXT NOT NULL,
                paper_id TEXT NOT NULL,
                pinned BOOLEAN NOT NULL DEFAULT FALSE,
                reading_status TEXT NOT NULL DEFAULT '',
                tags JSONB NOT NULL DEFAULT '[]'::jsonb,
                notes TEXT NOT NULL DEFAULT '',
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                PRIMARY KEY (user_id, paper_id),
                FOREIGN KEY (user_id, paper_id)
                    REFERENCES literature_user_papers(user_id, paper_id) ON DELETE CASCADE
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS literature_search_history (
                id BIGSERIAL PRIMARY KEY,
                user_id TEXT NOT NULL,
                query TEXT NOT NULL,
                sources JSONB NOT NULL DEFAULT '[]'::jsonb,
                year_from INTEGER,
                year_to INTEGER,
                result_count INTEGER NOT NULL DEFAULT 0,
                inserted INTEGER NOT NULL DEFAULT 0,
                updated INTEGER NOT NULL DEFAULT 0,
                persisted BOOLEAN NOT NULL DEFAULT FALSE,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_literature_search_history_user_created "
            "ON literature_search_history (user_id, created_at DESC)",
            "ALTER TABLE literature_ingest_runs ADD COLUMN IF NOT EXISTS owner_user_id TEXT",
            "CREATE INDEX IF NOT EXISTS idx_literature_ingest_runs_owner_created "
            "ON literature_ingest_runs (owner_user_id, created_at DESC)",
        )
        try:
            with self.connect() as connection, connection.cursor() as cursor:
                for statement in statements:
                    cursor.execute(statement)
                cursor.execute(
                    "SELECT 1 FROM literature_meta WHERE key = 'public_pool_backfill_v1'"
                )
                if cursor.fetchone() is None:
                    cursor.execute(
                        """
                        UPDATE literature_papers p
                        SET public_pool = TRUE,
                            public_at = COALESCE(p.public_at, p.created_at)
                        WHERE p.public_pool = FALSE
                          AND NOT EXISTS (
                              SELECT 1
                              FROM literature_user_papers up
                              WHERE up.paper_id = p.id
                          )
                        """
                    )
                    cursor.execute(
                        """
                        INSERT INTO literature_meta (key, value)
                        VALUES ('public_revision', '1'::jsonb)
                        ON CONFLICT (key) DO UPDATE SET
                            value = to_jsonb(
                                COALESCE((literature_meta.value #>> '{}')::bigint, 0) + 1
                            ),
                            updated_at = NOW()
                        """
                    )
                    cursor.execute(
                        """
                        INSERT INTO literature_meta (key, value)
                        VALUES ('public_pool_backfill_v1', 'true'::jsonb)
                        ON CONFLICT (key) DO NOTHING
                        """
                    )
                apply_schema_comments(cursor, CORE_SCHEMA_TABLES)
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
                         affiliation, author_relation_notes, subdomain, content_hash, raw_payload,
                         public_pool, public_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, TRUE, NOW())
                    ON CONFLICT (dedup_key) DO UPDATE
                    SET title = EXCLUDED.title,
                        public_pool = TRUE,
                        public_at = COALESCE(literature_papers.public_at, NOW())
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
            cursor.execute(
                """
                INSERT INTO literature_meta (key, value)
                VALUES ('public_revision', '1'::jsonb)
                ON CONFLICT (key) DO UPDATE SET
                    value = to_jsonb(
                        COALESCE((literature_meta.value #>> '{}')::bigint, 0) + 1
                    ),
                    updated_at = NOW()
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
                       p.author_relation_notes, p.subdomain, p.doi, p.pdf_url,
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
                        "pdfUrl": row[14],
                        "topicId": row[15],
                        "membership": row[16],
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

    def load_public_snapshot(self) -> dict[str, Any]:
        if not self.available:
            raise RuntimeError("PostgreSQL repository is not available")
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT p.id, p.title, p.abstract, p.authors, p.citations, p.source,
                       p.url, p.year, p.keywords, p.venue, p.affiliation,
                       p.author_relation_notes, p.subdomain, p.doi, p.pdf_url,
                       t.topic_id, t.probability, p.public_at
                FROM literature_papers p
                LEFT JOIN literature_paper_topics t ON t.paper_id = p.id
                WHERE p.public_pool = TRUE
                ORDER BY COALESCE(p.public_at, p.created_at), p.id
                """
            )
            papers = [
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
                    "pdfUrl": row[14],
                    "topicId": row[15],
                    "membership": row[16],
                    "addedAt": row[17],
                    "addedVia": "public_pool",
                    "sourceQuery": "",
                }
                for row in cursor.fetchall()
            ]
        return {"papers": papers, "evolution": None, "deriveEvolution": True}

    def load_user_snapshot(self, user_id: str) -> dict[str, Any]:
        if not self.available:
            raise RuntimeError("PostgreSQL repository is not available")
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT p.id, p.title, p.abstract, p.authors, p.citations, p.source,
                       p.url, p.year, p.keywords, p.venue, p.affiliation,
                       p.author_relation_notes, p.subdomain, p.doi, p.pdf_url,
                       t.topic_id, t.probability, up.added_at, up.added_via,
                       up.source_query, up.last_seen_at
                FROM literature_user_papers up
                JOIN literature_papers p ON p.id = up.paper_id
                LEFT JOIN literature_paper_topics t ON t.paper_id = p.id
                WHERE up.user_id = %s
                ORDER BY up.added_at, p.id
                """,
                (user_id,),
            )
            papers = [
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
                    "pdfUrl": row[14],
                    "topicId": row[15],
                    "membership": row[16],
                    "addedAt": row[17],
                    "addedVia": row[18],
                    "sourceQuery": row[19],
                    "lastSeenAt": row[20],
                }
                for row in cursor.fetchall()
            ]
        return {"papers": papers, "evolution": None, "deriveEvolution": True}

    def get_user_revision(self, user_id: str) -> int:
        if not self.available:
            return 0
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO literature_user_libraries (user_id, revision)
                VALUES (%s, 0)
                ON CONFLICT (user_id) DO NOTHING
                """,
                (user_id,),
            )
            cursor.execute(
                "SELECT revision FROM literature_user_libraries WHERE user_id = %s",
                (user_id,),
            )
            row = cursor.fetchone()
        return int(row[0]) if row else 0

    def bump_user_revision(self, user_id: str) -> int:
        if not self.available:
            return 0
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO literature_user_libraries (user_id, revision)
                VALUES (%s, 1)
                ON CONFLICT (user_id) DO UPDATE
                SET revision = literature_user_libraries.revision + 1,
                    updated_at = NOW()
                RETURNING revision
                """,
                (user_id,),
            )
            return int(cursor.fetchone()[0])

    def get_canonical_revision(self) -> int:
        if not self.available:
            return 0
        try:
            with self.connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    "SELECT (value #>> '{}')::bigint FROM literature_meta "
                    "WHERE key = 'papers_revision'"
                )
                row = cursor.fetchone()
            return int(row[0]) if row and row[0] is not None else 0
        except Exception as exc:
            logger.warning("Failed to read paper metadata revision: %s", exc)
            return 0

    def get_public_revision(self) -> int:
        if not self.available:
            return 0
        try:
            with self.connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    "SELECT (value #>> '{}')::bigint FROM literature_meta "
                    "WHERE key = 'public_revision'"
                )
                row = cursor.fetchone()
            return int(row[0]) if row and row[0] is not None else 0
        except Exception as exc:
            logger.warning("Failed to read public pool revision: %s", exc)
            return 0

    def get_user_cache_stamp(self, user_id: str) -> tuple[int, int]:
        return self.get_user_revision(user_id), self.get_canonical_revision()

    def get_public_cache_stamp(self) -> int:
        return self.get_public_revision()

    def list_user_papers(self, user_id: str, limit: int = 100) -> list[dict[str, Any]]:
        if not self.available:
            return []
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT p.id, p.title, p.year, p.citations, p.doi, p.source,
                       up.added_at, up.added_via, up.source_query
                FROM literature_user_papers up
                JOIN literature_papers p ON p.id = up.paper_id
                WHERE up.user_id = %s
                ORDER BY up.added_at DESC, p.id
                LIMIT %s
                """,
                (user_id, max(1, min(int(limit), 500))),
            )
            rows = cursor.fetchall()
        return [
            {
                "id": row[0],
                "title": row[1],
                "year": row[2],
                "citations": row[3],
                "doi": row[4],
                "source": row[5],
                "addedAt": _iso(row[6]),
                "addedVia": row[7],
                "sourceQuery": row[8],
            }
            for row in rows
        ]

    def count_user_papers(self, user_id: str) -> int:
        if not self.available:
            return 0
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT COUNT(*) FROM literature_user_papers WHERE user_id = %s",
                (user_id,),
            )
            return int(cursor.fetchone()[0])

    def remove_user_paper(self, user_id: str, paper_id: str) -> bool:
        if not self.available:
            return False
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM literature_user_papers WHERE user_id = %s AND paper_id = %s RETURNING paper_id",
                (user_id, paper_id),
            )
            deleted = cursor.fetchone() is not None
            if deleted:
                cursor.execute(
                    """
                    INSERT INTO literature_user_libraries (user_id, revision)
                    VALUES (%s, 1)
                    ON CONFLICT (user_id) DO UPDATE
                    SET revision = literature_user_libraries.revision + 1,
                        updated_at = NOW()
                    """,
                    (user_id,),
                )
        return deleted

    def assign_papers_to_user(
        self,
        user_id: str,
        paper_ids: list[str],
        *,
        added_via: str = "migration",
    ) -> int:
        if not self.available or not paper_ids:
            return 0
        with self.connect() as connection, connection.cursor() as cursor:
            added = 0
            for paper_id in paper_ids:
                cursor.execute(
                    """
                    INSERT INTO literature_user_papers (user_id, paper_id, added_via)
                    SELECT %s, id, %s FROM literature_papers WHERE id = %s
                    ON CONFLICT (user_id, paper_id) DO NOTHING
                    RETURNING paper_id
                    """,
                    (user_id, added_via, paper_id),
                )
                if cursor.fetchone() is not None:
                    added += 1
            if added:
                cursor.execute(
                    """
                    INSERT INTO literature_user_libraries (user_id, revision)
                    VALUES (%s, 1)
                    ON CONFLICT (user_id) DO UPDATE
                    SET revision = literature_user_libraries.revision + 1,
                        updated_at = NOW()
                    """,
                    (user_id,),
                )
        return added

    def record_search(
        self,
        user_id: str,
        *,
        query: str,
        sources: list[str],
        year_from: int | None,
        year_to: int | None,
        result_count: int,
        inserted: int = 0,
        updated: int = 0,
        persisted: bool = False,
    ) -> None:
        if not self.available:
            return
        from psycopg.types.json import Jsonb

        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO literature_search_history
                    (user_id, query, sources, year_from, year_to, result_count,
                     inserted, updated, persisted)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    user_id,
                    query[:500],
                    Jsonb(sources),
                    year_from,
                    year_to,
                    int(result_count),
                    int(inserted),
                    int(updated),
                    bool(persisted),
                ),
            )

    def upsert_papers(
        self,
        papers: list[dict[str, Any]],
        *,
        user_id: str | None = None,
        added_via: str = "import",
        source_query: str = "",
        source_thread_id: str = "",
        source_run_id: str = "",
        public_pool: bool = False,
    ) -> dict[str, Any]:
        from psycopg.types.json import Jsonb

        if not self.available:
            raise RuntimeError("PostgreSQL repository is not available")
        inserted = 0
        updated = 0
        skipped = 0
        paper_ids: list[str] = []
        touched_library = False
        touched_canonical = False
        touched_public = False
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
                         citations, source, url, pdf_url, year, keywords, keywords_json, venue,
                         affiliation, author_relation_notes, subdomain, content_hash, raw_payload,
                         public_pool, public_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s, %s, CASE WHEN %s THEN NOW() ELSE NULL END)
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
                        pdf_url = EXCLUDED.pdf_url,
                        year = EXCLUDED.year,
                        keywords = EXCLUDED.keywords,
                        keywords_json = EXCLUDED.keywords_json,
                        venue = EXCLUDED.venue,
                        affiliation = EXCLUDED.affiliation,
                        author_relation_notes = EXCLUDED.author_relation_notes,
                        subdomain = EXCLUDED.subdomain,
                        content_hash = EXCLUDED.content_hash,
                        raw_payload = EXCLUDED.raw_payload,
                        public_pool = literature_papers.public_pool OR EXCLUDED.public_pool,
                        public_at = CASE
                            WHEN literature_papers.public_pool THEN literature_papers.public_at
                            ELSE EXCLUDED.public_at
                        END,
                        updated_at = NOW()
                    RETURNING id, (xmax = 0) AS inserted, public_pool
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
                        str(paper.get("pdf_url") or ""),
                        paper.get("year"),
                        str(paper.get("keywords") or ""),
                        Jsonb(paper.get("keywords_json") or []),
                        str(paper.get("venue") or ""),
                        str(paper.get("affiliation") or ""),
                        str(paper.get("author_relation_notes") or ""),
                        str(paper.get("subdomain") or ""),
                        str(paper.get("content_hash") or ""),
                        Jsonb(paper.get("raw_payload") or {}),
                        bool(public_pool),
                        bool(public_pool),
                    ),
                )
                stored_id, was_inserted, stored_public = cursor.fetchone()
                if stored_id not in paper_ids:
                    paper_ids.append(str(stored_id))
                touched_canonical = True
                touched_public = touched_public or bool(stored_public)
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
                if user_id:
                    cursor.execute(
                        """
                        INSERT INTO literature_user_papers
                            (user_id, paper_id, added_via, source_query,
                             source_thread_id, source_run_id)
                        VALUES (%s, %s, %s, %s, %s, %s)
                        ON CONFLICT (user_id, paper_id) DO UPDATE SET
                            last_seen_at = NOW(),
                            added_via = CASE
                                WHEN literature_user_papers.added_via = 'import'
                                    THEN EXCLUDED.added_via
                                ELSE literature_user_papers.added_via
                            END,
                            source_query = CASE
                                WHEN EXCLUDED.source_query <> ''
                                    THEN EXCLUDED.source_query
                                ELSE literature_user_papers.source_query
                            END
                        RETURNING (xmax = 0) AS inserted
                        """,
                        (
                            user_id,
                            stored_id,
                            added_via[:40],
                            source_query[:500],
                            source_thread_id[:200],
                            source_run_id[:200],
                        ),
                    )
                    library_inserted = bool(cursor.fetchone()[0])
                    if library_inserted:
                        inserted += 1
                    else:
                        updated += 1
                    touched_library = True
                elif was_inserted:
                    inserted += 1
                else:
                    updated += 1
            revision: int | None = None
            if user_id and touched_library:
                cursor.execute(
                    """
                    INSERT INTO literature_user_libraries (user_id, revision)
                    VALUES (%s, 1)
                    ON CONFLICT (user_id) DO UPDATE
                    SET revision = literature_user_libraries.revision + 1,
                        updated_at = NOW()
                    RETURNING revision
                    """,
                    (user_id,),
                )
                revision = int(cursor.fetchone()[0])
            if touched_canonical:
                cursor.execute(
                    """
                    INSERT INTO literature_meta (key, value)
                    VALUES ('papers_revision', '1'::jsonb)
                    ON CONFLICT (key) DO UPDATE SET
                        value = to_jsonb(
                            COALESCE((literature_meta.value #>> '{}')::bigint, 0) + 1
                        ),
                        updated_at = NOW()
                    """
                )
            if touched_public:
                cursor.execute(
                    """
                    INSERT INTO literature_meta (key, value)
                    VALUES ('public_revision', '1'::jsonb)
                    ON CONFLICT (key) DO UPDATE SET
                        value = to_jsonb(
                            COALESCE((literature_meta.value #>> '{}')::bigint, 0) + 1
                        ),
                        updated_at = NOW()
                    """
                )
        result: dict[str, Any] = {
            "inserted": inserted,
            "updated": updated,
            "skipped": skipped,
            "paperIds": paper_ids,
        }
        if revision is not None:
            result["revision"] = revision
        return result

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
        owner_user_id: str | None = None,
    ) -> str:
        from psycopg.types.json import Jsonb

        if not self.available:
            raise RuntimeError("PostgreSQL repository is not available")
        run_id = uuid.uuid4().hex
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO literature_ingest_runs
                    (id, kind, trigger, status, sources, queries, params, owner_user_id)
                VALUES (%s, %s, %s, 'queued', %s, %s, %s, %s)
                """,
                (
                    run_id,
                    kind,
                    trigger,
                    Jsonb(sources or []),
                    Jsonb(queries or []),
                    Jsonb(params or {}),
                    owner_user_id,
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
            "ownerUserId": row[15] if len(row) > 15 else None,
        }

    _RUN_COLUMNS = (
        "id, kind, trigger, status, sources, queries, params, fetched, inserted, "
        "updated, skipped, error, created_at, started_at, finished_at, owner_user_id"
    )

    def list_runs(
        self,
        limit: int = 20,
        *,
        owner_user_id: str | None = None,
        include_system: bool = False,
    ) -> list[dict[str, Any]]:
        if not self.available:
            return []
        with self.connect() as connection, connection.cursor() as cursor:
            if owner_user_id is None:
                cursor.execute(
                    f"SELECT {self._RUN_COLUMNS} FROM literature_ingest_runs "
                    "ORDER BY created_at DESC LIMIT %s",
                    (max(1, min(limit, 100)),),
                )
            elif include_system:
                cursor.execute(
                    f"SELECT {self._RUN_COLUMNS} FROM literature_ingest_runs "
                    "WHERE owner_user_id = %s OR owner_user_id IS NULL "
                    "ORDER BY created_at DESC LIMIT %s",
                    (owner_user_id, max(1, min(limit, 100))),
                )
            else:
                cursor.execute(
                    f"SELECT {self._RUN_COLUMNS} FROM literature_ingest_runs "
                    "WHERE owner_user_id = %s "
                    "ORDER BY created_at DESC LIMIT %s",
                    (owner_user_id, max(1, min(limit, 100))),
                )
            return [self._run_from_row(row) for row in cursor.fetchall()]

    def get_run(
        self,
        run_id: str,
        *,
        owner_user_id: str | None = None,
        include_system: bool = False,
    ) -> dict[str, Any] | None:
        if not self.available:
            return None
        with self.connect() as connection, connection.cursor() as cursor:
            if owner_user_id is None:
                cursor.execute(
                    f"SELECT {self._RUN_COLUMNS} FROM literature_ingest_runs WHERE id = %s",
                    (run_id,),
                )
            elif include_system:
                cursor.execute(
                    f"SELECT {self._RUN_COLUMNS} FROM literature_ingest_runs "
                    "WHERE id = %s AND (owner_user_id = %s OR owner_user_id IS NULL)",
                    (run_id, owner_user_id),
                )
            else:
                cursor.execute(
                    f"SELECT {self._RUN_COLUMNS} FROM literature_ingest_runs "
                    "WHERE id = %s AND owner_user_id = %s",
                    (run_id, owner_user_id),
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
                          r.error, r.created_at, r.started_at, r.finished_at,
                          r.owner_user_id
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
