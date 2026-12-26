from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

logger = logging.getLogger(__name__)


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


class ResearchRepository:
    """Persist citation explorations and evidence matrices in PostgreSQL."""

    def __init__(self, database_url: str) -> None:
        self.database_url = (database_url or "").strip()
        self.available = False
        self.last_error = ""

    def connect(self):
        import psycopg

        return psycopg.connect(self.database_url, connect_timeout=4)

    def ensure_schema(self) -> bool:
        if not self.database_url:
            self.available = False
            self.last_error = "DATABASE_URL is not configured"
            return False
        statements = (
            "CREATE SCHEMA IF NOT EXISTS research",
            """
            CREATE TABLE IF NOT EXISTS research.citation_explorations (
                id TEXT PRIMARY KEY,
                owner_user_id TEXT NOT NULL,
                scope TEXT NOT NULL DEFAULT 'personal',
                seeds JSONB NOT NULL DEFAULT '[]'::jsonb,
                direction TEXT NOT NULL DEFAULT 'both',
                limit_mode TEXT NOT NULL DEFAULT 'limited',
                limit_per_seed BIGINT,
                year_from INTEGER,
                year_to INTEGER,
                source TEXT NOT NULL DEFAULT 'auto',
                status TEXT NOT NULL DEFAULT 'queued',
                attempts INTEGER NOT NULL DEFAULT 0,
                max_attempts INTEGER NOT NULL DEFAULT 3,
                error TEXT NOT NULL DEFAULT '',
                warnings JSONB NOT NULL DEFAULT '[]'::jsonb,
                progress JSONB NOT NULL DEFAULT '{}'::jsonb,
                candidate_count INTEGER NOT NULL DEFAULT 0,
                available_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                started_at TIMESTAMPTZ,
                finished_at TIMESTAMPTZ,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """,
            "CREATE INDEX IF NOT EXISTS research_citation_owner_idx "
            "ON research.citation_explorations (owner_user_id, created_at DESC)",
            "CREATE INDEX IF NOT EXISTS research_citation_claim_idx "
            "ON research.citation_explorations (status, available_at, created_at)",
            "ALTER TABLE research.citation_explorations "
            "ADD COLUMN IF NOT EXISTS limit_mode TEXT NOT NULL DEFAULT 'limited'",
            "ALTER TABLE research.citation_explorations "
            "ADD COLUMN IF NOT EXISTS progress JSONB NOT NULL DEFAULT '{}'::jsonb",
            "ALTER TABLE research.citation_explorations "
            "ALTER COLUMN limit_per_seed DROP NOT NULL",
            "ALTER TABLE research.citation_explorations "
            "ALTER COLUMN limit_per_seed TYPE BIGINT",
            """
            CREATE TABLE IF NOT EXISTS research.citation_candidates (
                id TEXT PRIMARY KEY,
                exploration_id TEXT NOT NULL
                    REFERENCES research.citation_explorations(id) ON DELETE CASCADE,
                candidate_key TEXT NOT NULL,
                title TEXT NOT NULL DEFAULT '',
                year INTEGER,
                doi TEXT NOT NULL DEFAULT '',
                citations INTEGER NOT NULL DEFAULT 0,
                venue TEXT NOT NULL DEFAULT '',
                decision TEXT NOT NULL DEFAULT 'candidate',
                imported_paper_id TEXT NOT NULL DEFAULT '',
                record JSONB NOT NULL DEFAULT '{}'::jsonb,
                relation_types JSONB NOT NULL DEFAULT '[]'::jsonb,
                seed_paper_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
                seed_titles JSONB NOT NULL DEFAULT '[]'::jsonb,
                paths JSONB NOT NULL DEFAULT '[]'::jsonb,
                sources JSONB NOT NULL DEFAULT '[]'::jsonb,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                UNIQUE (exploration_id, candidate_key)
            )
            """,
            "CREATE INDEX IF NOT EXISTS research_candidate_exploration_idx "
            "ON research.citation_candidates (exploration_id, citations DESC)",
            """
            CREATE TABLE IF NOT EXISTS research.matrix_projects (
                id TEXT PRIMARY KEY,
                owner_user_id TEXT NOT NULL,
                title TEXT NOT NULL,
                research_question TEXT NOT NULL DEFAULT '',
                template TEXT NOT NULL DEFAULT 'cs-ai',
                scope TEXT NOT NULL DEFAULT 'personal',
                status TEXT NOT NULL DEFAULT 'queued',
                error TEXT NOT NULL DEFAULT '',
                extractor_model TEXT NOT NULL DEFAULT '',
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                completed_at TIMESTAMPTZ
            )
            """,
            "CREATE INDEX IF NOT EXISTS research_matrix_owner_idx "
            "ON research.matrix_projects (owner_user_id, created_at DESC)",
            """
            CREATE TABLE IF NOT EXISTS research.matrix_columns (
                project_id TEXT NOT NULL
                    REFERENCES research.matrix_projects(id) ON DELETE CASCADE,
                column_key TEXT NOT NULL,
                name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                position INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (project_id, column_key)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS research.matrix_rows (
                id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL
                    REFERENCES research.matrix_projects(id) ON DELETE CASCADE,
                paper_id TEXT NOT NULL,
                title TEXT NOT NULL DEFAULT '',
                year INTEGER,
                status TEXT NOT NULL DEFAULT 'queued',
                error TEXT NOT NULL DEFAULT '',
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                UNIQUE (project_id, paper_id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS research.matrix_cells (
                project_id TEXT NOT NULL,
                row_id TEXT NOT NULL,
                column_key TEXT NOT NULL,
                value TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'unverified',
                confidence TEXT NOT NULL DEFAULT '',
                extractor_note TEXT NOT NULL DEFAULT '',
                updated_by TEXT NOT NULL DEFAULT 'ai',
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                PRIMARY KEY (project_id, row_id, column_key),
                FOREIGN KEY (row_id) REFERENCES research.matrix_rows(id) ON DELETE CASCADE
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS research.matrix_cell_evidence (
                id BIGSERIAL PRIMARY KEY,
                project_id TEXT NOT NULL,
                row_id TEXT NOT NULL,
                column_key TEXT NOT NULL,
                chunk_id TEXT NOT NULL DEFAULT '',
                paper_id TEXT NOT NULL,
                page_start INTEGER,
                page_end INTEGER,
                section TEXT NOT NULL DEFAULT '',
                subsection TEXT NOT NULL DEFAULT '',
                quote TEXT NOT NULL DEFAULT '',
                position INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY (project_id, row_id, column_key)
                    REFERENCES research.matrix_cells(project_id, row_id, column_key)
                    ON DELETE CASCADE
            )
            """,
            "CREATE INDEX IF NOT EXISTS research_matrix_evidence_cell_idx "
            "ON research.matrix_cell_evidence (project_id, row_id, column_key, position)",
            """
            CREATE TABLE IF NOT EXISTS research.matrix_jobs (
                id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL
                    REFERENCES research.matrix_projects(id) ON DELETE CASCADE,
                row_id TEXT NOT NULL
                    REFERENCES research.matrix_rows(id) ON DELETE CASCADE,
                status TEXT NOT NULL DEFAULT 'queued',
                attempts INTEGER NOT NULL DEFAULT 0,
                max_attempts INTEGER NOT NULL DEFAULT 3,
                error TEXT NOT NULL DEFAULT '',
                available_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                started_at TIMESTAMPTZ,
                finished_at TIMESTAMPTZ,
                UNIQUE (project_id, row_id)
            )
            """,
            "CREATE INDEX IF NOT EXISTS research_matrix_claim_idx "
            "ON research.matrix_jobs (status, available_at, created_at)",
            "COMMENT ON SCHEMA research IS '引文雪球探索与结构化证据矩阵。'",
            "COMMENT ON TABLE research.citation_explorations IS "
            "'一次按种子论文展开的引文探索会话，候选论文需人工确认后入库。'",
            "COMMENT ON TABLE research.citation_candidates IS "
            "'引文探索候选及其引用方向、种子来源和数据源信息。'",
            "COMMENT ON TABLE research.matrix_projects IS "
            "'证据矩阵项目，保存研究问题、模板、范围与处理状态。'",
            "COMMENT ON TABLE research.matrix_columns IS "
            "'证据矩阵字段定义，支持默认科研字段和用户补充字段。'",
            "COMMENT ON TABLE research.matrix_cells IS "
            "'证据矩阵单元格，区分模型草稿、人工确认和不适用状态。'",
            "COMMENT ON TABLE research.matrix_cell_evidence IS "
            "'单元格与 RAG 原文片段、页码和章节的证据关系。'",
            "COMMENT ON TABLE research.matrix_jobs IS "
            "'证据矩阵逐篇抽取任务，支持重试和中断恢复。'",
        )
        try:
            with self.connect() as connection, connection.cursor() as cursor:
                for statement in statements:
                    cursor.execute(statement)
            self.available = True
            self.last_error = ""
            return True
        except Exception as exc:
            self.available = False
            self.last_error = str(exc)
            logger.warning("Research schema initialization failed: %s", exc)
            return False

    # ------------------------------------------------------------------
    # 引文雪球
    # ------------------------------------------------------------------
    def load_seed_identities(self, paper_ids: list[str]) -> list[dict[str, Any]]:
        if not paper_ids:
            return []
        with self.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                """
                SELECT id, title, doi, source, url, pdf_url, year, raw_payload
                FROM literature_papers
                WHERE id = ANY(%s)
                """,
                (paper_ids,),
            )
            rows = {str(row["id"]): row for row in cursor.fetchall()}
        ordered: list[dict[str, Any]] = []
        for paper_id in paper_ids:
            row = rows.get(paper_id)
            if row is None:
                continue
            ordered.append(
                {
                    "paperId": str(row["id"]),
                    "title": str(row["title"] or ""),
                    "doi": str(row["doi"] or ""),
                    "source": str(row["source"] or ""),
                    "url": str(row["url"] or ""),
                    "pdfUrl": str(row["pdf_url"] or ""),
                    "year": row["year"],
                    "rawPayload": row["raw_payload"] or {},
                }
            )
        return ordered

    def create_citation_exploration(
        self,
        *,
        owner_user_id: str,
        scope: str,
        seeds: list[dict[str, Any]],
        direction: str,
        limit_mode: str,
        limit_per_seed: int | None,
        year_from: int | None,
        year_to: int | None,
        source: str,
    ) -> dict[str, Any]:
        exploration_id = "cit-" + uuid.uuid4().hex[:16]
        with self.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                """
                INSERT INTO research.citation_explorations
                    (id, owner_user_id, scope, seeds, direction, limit_mode,
                     limit_per_seed, year_from, year_to, source)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING *
                """,
                (
                    exploration_id,
                    owner_user_id,
                    scope,
                    Jsonb(seeds),
                    direction,
                    limit_mode,
                    limit_per_seed,
                    year_from,
                    year_to,
                    source,
                ),
            )
            row = cursor.fetchone()
        return self._serialize_citation_exploration(row, [])

    def claim_citation_exploration(self) -> dict[str, Any] | None:
        with self.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                """
                WITH next_job AS (
                    SELECT id
                    FROM research.citation_explorations
                    WHERE status = 'queued' AND available_at <= NOW()
                    ORDER BY created_at
                    FOR UPDATE SKIP LOCKED
                    LIMIT 1
                )
                UPDATE research.citation_explorations AS exploration
                SET status = 'running',
                    attempts = exploration.attempts + 1,
                    started_at = COALESCE(exploration.started_at, NOW()),
                    updated_at = NOW()
                FROM next_job
                WHERE exploration.id = next_job.id
                RETURNING exploration.*
                """
            )
            return cursor.fetchone()

    def requeue_interrupted_citation_explorations(self) -> int:
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE research.citation_explorations
                SET status = 'queued', available_at = NOW(), updated_at = NOW()
                WHERE status = 'running'
                """
            )
            return int(cursor.rowcount or 0)

    def update_citation_progress(
        self,
        exploration_id: str,
        progress: dict[str, Any],
    ) -> None:
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE research.citation_explorations
                SET progress = %s, updated_at = NOW()
                WHERE id = %s AND status = 'running'
                """,
                (Jsonb(progress), exploration_id),
            )

    def complete_citation_exploration(
        self,
        exploration_id: str,
        candidates: list[dict[str, Any]],
        warnings: list[str] | None = None,
    ) -> None:
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM research.citation_candidates WHERE exploration_id = %s",
                (exploration_id,),
            )
            for candidate in candidates:
                cursor.execute(
                    """
                    INSERT INTO research.citation_candidates
                        (id, exploration_id, candidate_key, title, year, doi,
                         citations, venue, record, relation_types, seed_paper_ids,
                         seed_titles, paths, sources)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (exploration_id, candidate_key) DO UPDATE SET
                        title = EXCLUDED.title,
                        year = EXCLUDED.year,
                        doi = EXCLUDED.doi,
                        citations = EXCLUDED.citations,
                        venue = EXCLUDED.venue,
                        record = EXCLUDED.record,
                        relation_types = EXCLUDED.relation_types,
                        seed_paper_ids = EXCLUDED.seed_paper_ids,
                        seed_titles = EXCLUDED.seed_titles,
                        paths = EXCLUDED.paths,
                        sources = EXCLUDED.sources
                    """,
                    (
                        "cand-" + uuid.uuid4().hex[:16],
                        exploration_id,
                        candidate["candidateKey"],
                        candidate.get("title", ""),
                        candidate.get("year"),
                        candidate.get("doi", ""),
                        int(candidate.get("citations") or 0),
                        candidate.get("venue", ""),
                        Jsonb(candidate.get("record") or {}),
                        Jsonb(candidate.get("relationTypes") or []),
                        Jsonb(candidate.get("seedPaperIds") or []),
                        Jsonb(candidate.get("seedTitles") or []),
                        Jsonb(candidate.get("paths") or []),
                        Jsonb(candidate.get("sources") or []),
                    ),
                )
            cursor.execute(
                """
                UPDATE research.citation_explorations
                SET status = 'succeeded',
                    candidate_count = %s,
                    warnings = %s,
                    error = '',
                    finished_at = NOW(),
                    updated_at = NOW()
                WHERE id = %s
                """,
                (len(candidates), Jsonb(warnings or []), exploration_id),
            )

    def fail_citation_exploration(self, exploration_id: str, error: str) -> str:
        with self.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                """
                SELECT attempts, max_attempts
                FROM research.citation_explorations
                WHERE id = %s
                """,
                (exploration_id,),
            )
            row = cursor.fetchone()
            if row is None:
                return "missing"
            attempts = int(row["attempts"])
            max_attempts = int(row["max_attempts"])
            if attempts < max_attempts:
                delay = min(300, 10 * (2 ** max(0, attempts - 1)))
                cursor.execute(
                    """
                    UPDATE research.citation_explorations
                    SET status = 'queued',
                        error = %s,
                        available_at = %s,
                        updated_at = NOW()
                    WHERE id = %s
                    """,
                    (error[:4000], datetime.now().astimezone() + timedelta(seconds=delay), exploration_id),
                )
                return "queued"
            cursor.execute(
                """
                UPDATE research.citation_explorations
                SET status = 'failed', error = %s, finished_at = NOW(), updated_at = NOW()
                WHERE id = %s
                """,
                (error[:4000], exploration_id),
            )
            return "failed"

    def list_citation_explorations(
        self,
        owner_user_id: str,
        *,
        limit: int = 12,
    ) -> list[dict[str, Any]]:
        with self.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                """
                SELECT *
                FROM research.citation_explorations
                WHERE owner_user_id = %s
                ORDER BY created_at DESC
                LIMIT %s
                """,
                (owner_user_id, max(1, min(limit, 50))),
            )
            return [
                self._serialize_citation_exploration(row, [], include_candidates=False)
                for row in cursor.fetchall()
            ]

    def get_citation_exploration(
        self,
        owner_user_id: str,
        exploration_id: str,
    ) -> dict[str, Any] | None:
        with self.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                """
                SELECT *
                FROM research.citation_explorations
                WHERE id = %s AND owner_user_id = %s
                """,
                (exploration_id, owner_user_id),
            )
            row = cursor.fetchone()
            if row is None:
                return None
            cursor.execute(
                """
                SELECT *
                FROM research.citation_candidates
                WHERE exploration_id = %s
                ORDER BY citations DESC, year DESC NULLS LAST, title
                """,
                (exploration_id,),
            )
            candidates = [self._serialize_citation_candidate(item) for item in cursor.fetchall()]
        return self._serialize_citation_exploration(row, candidates)

    def get_citation_candidates_for_import(
        self,
        owner_user_id: str,
        exploration_id: str,
        candidate_ids: list[str],
    ) -> list[dict[str, Any]] | None:
        if not candidate_ids:
            return []
        with self.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                """
                SELECT id FROM research.citation_explorations
                WHERE id = %s AND owner_user_id = %s
                """,
                (exploration_id, owner_user_id),
            )
            if cursor.fetchone() is None:
                return None
            cursor.execute(
                """
                SELECT *
                FROM research.citation_candidates
                WHERE exploration_id = %s AND id = ANY(%s)
                ORDER BY citations DESC
                """,
                (exploration_id, candidate_ids),
            )
            return [self._serialize_citation_candidate(row) for row in cursor.fetchall()]

    def mark_citation_candidates_imported(
        self,
        exploration_id: str,
        candidate_ids: list[str],
        imported_paper_ids: list[str],
    ) -> None:
        if not candidate_ids or not imported_paper_ids:
            return
        with self.connect() as connection, connection.cursor() as cursor:
            for candidate_id, paper_id in zip(candidate_ids, imported_paper_ids):
                cursor.execute(
                    """
                    UPDATE research.citation_candidates
                    SET decision = 'imported', imported_paper_id = %s
                    WHERE exploration_id = %s AND id = %s
                    """,
                    (paper_id, exploration_id, candidate_id),
                )

    def decide_citation_candidates(
        self,
        owner_user_id: str,
        exploration_id: str,
        candidate_ids: list[str],
        decision: str,
    ) -> int:
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id FROM research.citation_explorations
                WHERE id = %s AND owner_user_id = %s
                """,
                (exploration_id, owner_user_id),
            )
            if cursor.fetchone() is None:
                return 0
            cursor.execute(
                """
                UPDATE research.citation_candidates
                SET decision = %s,
                    imported_paper_id = CASE WHEN %s = 'candidate' THEN '' ELSE imported_paper_id END
                WHERE exploration_id = %s AND id = ANY(%s)
                """,
                (decision, decision, exploration_id, candidate_ids),
            )
            return int(cursor.rowcount or 0)

    @staticmethod
    def _serialize_citation_exploration(
        row: dict[str, Any],
        candidates: list[dict[str, Any]],
        *,
        include_candidates: bool = True,
    ) -> dict[str, Any]:
        result = {
            "id": row["id"],
            "scope": row["scope"],
            "seeds": row.get("seeds") or [],
            "direction": row["direction"],
            "limitMode": row.get("limit_mode") or "limited",
            "limitPerSeed": row["limit_per_seed"],
            "yearFrom": row.get("year_from"),
            "yearTo": row.get("year_to"),
            "source": row["source"],
            "status": row["status"],
            "attempts": row["attempts"],
            "error": row.get("error") or "",
            "warnings": row.get("warnings") or [],
            "progress": row.get("progress") or {},
            "candidateCount": int(row.get("candidate_count") or 0),
            "createdAt": _iso(row.get("created_at")),
            "startedAt": _iso(row.get("started_at")),
            "finishedAt": _iso(row.get("finished_at")),
            "updatedAt": _iso(row.get("updated_at")),
        }
        if include_candidates:
            result["candidates"] = candidates
        return result

    @staticmethod
    def _serialize_citation_candidate(row: dict[str, Any]) -> dict[str, Any]:
        record = row.get("record") or {}
        return {
            "id": row["id"],
            "title": row.get("title") or record.get("title") or "",
            "year": row.get("year"),
            "doi": row.get("doi") or record.get("doi") or "",
            "citations": int(row.get("citations") or 0),
            "venue": row.get("venue") or record.get("venue") or "",
            "authors": record.get("authors") or [],
            "abstract": record.get("abstract") or "",
            "url": record.get("url") or "",
            "pdfUrl": record.get("pdf_url") or "",
            "keywords": record.get("keywords") or [],
            "relationTypes": row.get("relation_types") or [],
            "seedPaperIds": row.get("seed_paper_ids") or [],
            "seedTitles": row.get("seed_titles") or [],
            "paths": row.get("paths") or [],
            "sources": row.get("sources") or [],
            "decision": row.get("decision") or "candidate",
            "importedPaperId": row.get("imported_paper_id") or "",
            "record": record,
        }

    # ------------------------------------------------------------------
    # 证据矩阵
    # ------------------------------------------------------------------
    def create_matrix_project(
        self,
        *,
        owner_user_id: str,
        title: str,
        research_question: str,
        template: str,
        scope: str,
        columns: list[dict[str, str]],
        papers: list[dict[str, Any]],
    ) -> dict[str, Any]:
        project_id = "mat-" + uuid.uuid4().hex[:16]
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO research.matrix_projects
                    (id, owner_user_id, title, research_question, template, scope)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (project_id, owner_user_id, title, research_question, template, scope),
            )
            for position, column in enumerate(columns):
                cursor.execute(
                    """
                    INSERT INTO research.matrix_columns
                        (project_id, column_key, name, description, position)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (
                        project_id,
                        column["key"],
                        column["name"],
                        column.get("description", ""),
                        position,
                    ),
                )
            for paper in papers:
                row_id = "mrow-" + uuid.uuid4().hex[:16]
                cursor.execute(
                    """
                    INSERT INTO research.matrix_rows
                        (id, project_id, paper_id, title, year)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (
                        row_id,
                        project_id,
                        paper["id"],
                        paper.get("title") or "",
                        paper.get("year"),
                    ),
                )
                cursor.execute(
                    """
                    INSERT INTO research.matrix_jobs (id, project_id, row_id)
                    VALUES (%s, %s, %s)
                    """,
                    ("mjob-" + uuid.uuid4().hex[:16], project_id, row_id),
                )
        return self.get_matrix_project(owner_user_id, project_id) or {}

    def claim_matrix_job(self) -> dict[str, Any] | None:
        with self.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                """
                WITH next_job AS (
                    SELECT id
                    FROM research.matrix_jobs
                    WHERE status = 'queued' AND available_at <= NOW()
                    ORDER BY created_at
                    FOR UPDATE SKIP LOCKED
                    LIMIT 1
                )
                UPDATE research.matrix_jobs AS job
                SET status = 'running',
                    attempts = job.attempts + 1,
                    started_at = COALESCE(job.started_at, NOW())
                FROM next_job
                WHERE job.id = next_job.id
                RETURNING job.*
                """
            )
            job = cursor.fetchone()
            if job is None:
                return None
            cursor.execute(
                """
                SELECT project.*, row.paper_id AS job_paper_id, row.title AS job_paper_title,
                       row.year AS job_paper_year
                FROM research.matrix_projects AS project
                JOIN research.matrix_rows AS row ON row.id = %s
                WHERE project.id = %s
                """,
                (job["row_id"], job["project_id"]),
            )
            context = cursor.fetchone()
            if context is None:
                return None
            cursor.execute(
                """
                UPDATE research.matrix_projects
                SET status = 'running', updated_at = NOW()
                WHERE id = %s
                """,
                (job["project_id"],),
            )
            return {**job, "project": context}

    def get_matrix_columns(self, project_id: str) -> list[dict[str, str]]:
        with self.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                """
                SELECT column_key, name, description
                FROM research.matrix_columns
                WHERE project_id = %s
                ORDER BY position
                """,
                (project_id,),
            )
            return [
                {
                    "key": str(row["column_key"]),
                    "name": str(row["name"]),
                    "description": str(row["description"] or ""),
                }
                for row in cursor.fetchall()
            ]

    def requeue_interrupted_matrix_jobs(self) -> int:
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE research.matrix_jobs
                SET status = 'queued', available_at = NOW()
                WHERE status = 'running'
                """
            )
            count = int(cursor.rowcount or 0)
            cursor.execute(
                """
                UPDATE research.matrix_projects
                SET status = 'queued', updated_at = NOW()
                WHERE status = 'running'
                """
            )
            return count

    def load_matrix_chunks(self, paper_id: str, *, limit: int = 80) -> list[dict[str, Any]]:
        try:
            with self.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
                cursor.execute(
                    """
                    SELECT id, chunk_index, content, page_start, page_end, section, subsection
                    FROM rag.chunks
                    WHERE paper_id = %s
                    ORDER BY chunk_index
                    LIMIT %s
                    """,
                    (paper_id, max(1, min(limit, 200))),
                )
                return list(cursor.fetchall())
        except Exception as exc:
            logger.warning("Unable to load RAG chunks for %s: %s", paper_id, exc)
            return []

    def complete_matrix_job(
        self,
        *,
        project_id: str,
        row_id: str,
        job_id: str,
        cells: list[dict[str, Any]],
        extractor_model: str,
        no_evidence: bool = False,
        error: str = "",
    ) -> None:
        with self.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            for cell in cells:
                column_key = str(cell["columnKey"])
                cursor.execute(
                    """
                    SELECT status, updated_by
                    FROM research.matrix_cells
                    WHERE project_id = %s AND row_id = %s AND column_key = %s
                    """,
                    (project_id, row_id, column_key),
                )
                existing = cursor.fetchone()
                if existing and (
                    existing["updated_by"] == "user" or existing["status"] == "verified"
                ):
                    continue
                cursor.execute(
                    """
                    INSERT INTO research.matrix_cells
                        (project_id, row_id, column_key, value, status, confidence,
                         extractor_note, updated_by, updated_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, 'ai', NOW())
                    ON CONFLICT (project_id, row_id, column_key) DO UPDATE SET
                        value = EXCLUDED.value,
                        status = EXCLUDED.status,
                        confidence = EXCLUDED.confidence,
                        extractor_note = EXCLUDED.extractor_note,
                        updated_by = 'ai',
                        updated_at = NOW()
                    """,
                    (
                        project_id,
                        row_id,
                        column_key,
                        str(cell.get("value") or "")[:12000],
                        str(cell.get("status") or "unverified"),
                        str(cell.get("confidence") or "")[:20],
                        str(cell.get("note") or "")[:2000],
                    ),
                )
                cursor.execute(
                    """
                    DELETE FROM research.matrix_cell_evidence
                    WHERE project_id = %s AND row_id = %s AND column_key = %s
                    """,
                    (project_id, row_id, column_key),
                )
                for position, evidence in enumerate(cell.get("evidence") or []):
                    cursor.execute(
                        """
                        INSERT INTO research.matrix_cell_evidence
                            (project_id, row_id, column_key, chunk_id, paper_id,
                             page_start, page_end, section, subsection, quote, position)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            project_id,
                            row_id,
                            column_key,
                            str(evidence.get("chunkId") or ""),
                            str(evidence.get("paperId") or ""),
                            evidence.get("pageStart"),
                            evidence.get("pageEnd"),
                            str(evidence.get("section") or ""),
                            str(evidence.get("subsection") or ""),
                            str(evidence.get("quote") or ""),
                            position,
                        ),
                    )
            row_status = "no_evidence" if no_evidence else "succeeded"
            cursor.execute(
                """
                UPDATE research.matrix_rows
                SET status = %s, error = %s, updated_at = NOW()
                WHERE id = %s
                """,
                (row_status, error[:4000], row_id),
            )
            cursor.execute(
                """
                UPDATE research.matrix_jobs
                SET status = CASE WHEN %s THEN 'failed' ELSE 'succeeded' END,
                    error = %s,
                    finished_at = NOW()
                WHERE id = %s
                """,
                (no_evidence, error[:4000], job_id),
            )
            if extractor_model:
                cursor.execute(
                    """
                    UPDATE research.matrix_projects
                    SET extractor_model = %s, updated_at = NOW()
                    WHERE id = %s
                    """,
                    (extractor_model[:200], project_id),
                )
            self._refresh_matrix_project_status(cursor, project_id)

    def fail_matrix_job(self, job: dict[str, Any], error: str) -> str:
        job_id = str(job["id"])
        project_id = str(job["project_id"])
        row_id = str(job["row_id"])
        attempts = int(job.get("attempts") or 0)
        max_attempts = int(job.get("max_attempts") or 3)
        with self.connect() as connection, connection.cursor() as cursor:
            if attempts < max_attempts:
                delay = min(300, 10 * (2 ** max(0, attempts - 1)))
                cursor.execute(
                    """
                    UPDATE research.matrix_jobs
                    SET status = 'queued', error = %s, available_at = %s
                    WHERE id = %s
                    """,
                    (error[:4000], datetime.now().astimezone() + timedelta(seconds=delay), job_id),
                )
                cursor.execute(
                    """
                    UPDATE research.matrix_rows
                    SET status = 'queued', error = %s, updated_at = NOW()
                    WHERE id = %s
                    """,
                    (error[:4000], row_id),
                )
                outcome = "queued"
            else:
                cursor.execute(
                    """
                    UPDATE research.matrix_jobs
                    SET status = 'failed', error = %s, finished_at = NOW()
                    WHERE id = %s
                    """,
                    (error[:4000], job_id),
                )
                cursor.execute(
                    """
                    UPDATE research.matrix_rows
                    SET status = 'failed', error = %s, updated_at = NOW()
                    WHERE id = %s
                    """,
                    (error[:4000], row_id),
                )
                outcome = "failed"
            self._refresh_matrix_project_status(cursor, project_id)
        return outcome

    def _refresh_matrix_project_status(self, cursor, project_id: str) -> None:
        cursor.execute(
            """
            SELECT
                COUNT(*) FILTER (WHERE status IN ('queued', 'running')) AS active,
                COUNT(*) FILTER (WHERE status = 'succeeded') AS succeeded,
                COUNT(*) FILTER (WHERE status = 'failed') AS failed
            FROM research.matrix_jobs
            WHERE project_id = %s
            """,
            (project_id,),
        )
        counts = cursor.fetchone()
        if isinstance(counts, dict):
            active = int(counts["active"] or 0)
            succeeded = int(counts["succeeded"] or 0)
            failed = int(counts["failed"] or 0)
        else:
            active, succeeded, failed = (int(value or 0) for value in counts)
        if active:
            status = "running"
        elif failed and succeeded:
            status = "partial"
        elif failed:
            status = "failed"
        else:
            status = "completed"
        cursor.execute(
            """
            UPDATE research.matrix_projects
            SET status = %s,
                updated_at = NOW(),
                completed_at = CASE WHEN %s = 'running' THEN NULL ELSE NOW() END
            WHERE id = %s
            """,
            (status, status, project_id),
        )

    def list_matrix_projects(self, owner_user_id: str, *, limit: int = 20) -> list[dict[str, Any]]:
        with self.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                """
                SELECT project.*,
                    (SELECT COUNT(*) FROM research.matrix_rows AS row
                     WHERE row.project_id = project.id) AS row_count,
                    (SELECT COUNT(*) FROM research.matrix_cells AS cell
                     WHERE cell.project_id = project.id AND cell.status = 'verified') AS verified_count,
                    (SELECT COUNT(*) FROM research.matrix_cells AS cell
                     WHERE cell.project_id = project.id AND cell.status = 'unverified') AS unverified_count
                FROM research.matrix_projects AS project
                WHERE project.owner_user_id = %s
                ORDER BY project.created_at DESC
                LIMIT %s
                """,
                (owner_user_id, max(1, min(limit, 50))),
            )
            rows = cursor.fetchall()
        return [self._serialize_matrix_project(row, include_counts=True) for row in rows]

    def get_matrix_project(
        self,
        owner_user_id: str,
        project_id: str,
    ) -> dict[str, Any] | None:
        with self.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                """
                SELECT *
                FROM research.matrix_projects
                WHERE id = %s AND owner_user_id = %s
                """,
                (project_id, owner_user_id),
            )
            project = cursor.fetchone()
            if project is None:
                return None
            cursor.execute(
                """
                SELECT *
                FROM research.matrix_columns
                WHERE project_id = %s
                ORDER BY position
                """,
                (project_id,),
            )
            columns = [
                {
                    "key": row["column_key"],
                    "name": row["name"],
                    "description": row["description"],
                }
                for row in cursor.fetchall()
            ]
            cursor.execute(
                """
                SELECT *
                FROM research.matrix_rows
                WHERE project_id = %s
                ORDER BY created_at, title
                """,
                (project_id,),
            )
            rows = list(cursor.fetchall())
            cursor.execute(
                """
                SELECT *
                FROM research.matrix_cells
                WHERE project_id = %s
                ORDER BY row_id, column_key
                """,
                (project_id,),
            )
            cells = list(cursor.fetchall())
            cursor.execute(
                """
                SELECT *
                FROM research.matrix_cell_evidence
                WHERE project_id = %s
                ORDER BY row_id, column_key, position, id
                """,
                (project_id,),
            )
            evidence_rows = list(cursor.fetchall())
        evidence_map: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for item in evidence_rows:
            key = (str(item["row_id"]), str(item["column_key"]))
            evidence_map.setdefault(key, []).append(
                {
                    "chunkId": item["chunk_id"],
                    "paperId": item["paper_id"],
                    "pageStart": item["page_start"],
                    "pageEnd": item["page_end"],
                    "section": item["section"],
                    "subsection": item["subsection"],
                    "quote": item["quote"],
                }
            )
        cell_map = {
            (str(item["row_id"]), str(item["column_key"])): item for item in cells
        }
        serialized_rows: list[dict[str, Any]] = []
        for row in rows:
            row_cells: dict[str, dict[str, Any]] = {}
            for column in columns:
                key = (str(row["id"]), column["key"])
                item = cell_map.get(key)
                row_cells[column["key"]] = {
                    "value": (item or {}).get("value") or "",
                    "status": (item or {}).get("status") or "queued",
                    "confidence": (item or {}).get("confidence") or "",
                    "note": (item or {}).get("extractor_note") or "",
                    "updatedBy": (item or {}).get("updated_by") or "",
                    "updatedAt": _iso((item or {}).get("updated_at")),
                    "evidence": evidence_map.get(key, []),
                }
            serialized_rows.append(
                {
                    "id": row["id"],
                    "paperId": row["paper_id"],
                    "title": row["title"],
                    "year": row["year"],
                    "status": row["status"],
                    "error": row["error"],
                    "cells": row_cells,
                }
            )
        project["row_count"] = len(serialized_rows)
        project["verified_count"] = sum(
            1 for item in cells if item.get("status") == "verified"
        )
        project["unverified_count"] = sum(
            1 for item in cells if item.get("status") == "unverified"
        )
        result = self._serialize_matrix_project(
            project,
            rows=serialized_rows,
            columns=columns,
            include_counts=True,
        )
        return result

    def update_matrix_cell(
        self,
        *,
        owner_user_id: str,
        project_id: str,
        row_id: str,
        column_key: str,
        value: str,
        status: str,
        note: str,
    ) -> dict[str, Any] | None:
        with self.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                """
                INSERT INTO research.matrix_cells
                    (project_id, row_id, column_key, value, status,
                     extractor_note, updated_by, updated_at)
                SELECT row.project_id, row.id, column_def.column_key,
                       %s, %s, %s, 'user', NOW()
                FROM research.matrix_rows AS row
                JOIN research.matrix_projects AS project
                  ON project.id = row.project_id
                JOIN research.matrix_columns AS column_def
                  ON column_def.project_id = row.project_id
                 AND column_def.column_key = %s
                WHERE row.project_id = %s
                  AND row.id = %s
                  AND project.owner_user_id = %s
                ON CONFLICT (project_id, row_id, column_key) DO UPDATE SET
                    value = EXCLUDED.value,
                    status = EXCLUDED.status,
                    extractor_note = EXCLUDED.extractor_note,
                    updated_by = 'user',
                    updated_at = NOW()
                RETURNING *
                """,
                (
                    value[:12000],
                    status,
                    note[:2000],
                    column_key,
                    project_id,
                    row_id,
                    owner_user_id,
                ),
            )
            row = cursor.fetchone()
            if row is None:
                return None
            cursor.execute(
                """
                SELECT *
                FROM research.matrix_cell_evidence
                WHERE project_id = %s AND row_id = %s AND column_key = %s
                ORDER BY position, id
                """,
                (project_id, row_id, column_key),
            )
            evidence = [
                {
                    "chunkId": item["chunk_id"],
                    "paperId": item["paper_id"],
                    "pageStart": item["page_start"],
                    "pageEnd": item["page_end"],
                    "section": item["section"],
                    "subsection": item["subsection"],
                    "quote": item["quote"],
                }
                for item in cursor.fetchall()
            ]
            cursor.execute(
                """
                UPDATE research.matrix_projects
                SET updated_at = NOW()
                WHERE id = %s
                """,
                (project_id,),
            )
        return {
            "value": row["value"],
            "status": row["status"],
            "confidence": row["confidence"],
            "note": row["extractor_note"],
            "updatedBy": row["updated_by"],
            "updatedAt": _iso(row["updated_at"]),
            "evidence": evidence,
        }

    def retry_matrix_project(self, owner_user_id: str, project_id: str) -> bool:
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id FROM research.matrix_projects
                WHERE id = %s AND owner_user_id = %s
                """,
                (project_id, owner_user_id),
            )
            if cursor.fetchone() is None:
                return False
            cursor.execute(
                """
                UPDATE research.matrix_jobs AS job
                SET status = 'queued', attempts = 0, error = '', available_at = NOW(),
                    started_at = NULL, finished_at = NULL
                FROM research.matrix_rows AS row
                WHERE job.project_id = %s
                  AND row.id = job.row_id
                  AND (job.status = 'failed' OR row.status = 'no_evidence')
                """,
                (project_id,),
            )
            cursor.execute(
                """
                UPDATE research.matrix_rows AS row
                SET status = 'queued', error = '', updated_at = NOW()
                FROM research.matrix_jobs AS job
                WHERE row.project_id = %s AND job.row_id = row.id AND job.status = 'queued'
                """,
                (project_id,),
            )
            cursor.execute(
                """
                UPDATE research.matrix_projects
                SET status = 'queued', error = '', completed_at = NULL, updated_at = NOW()
                WHERE id = %s
                """,
                (project_id,),
            )
        return True

    @staticmethod
    def _serialize_matrix_project(
        row: dict[str, Any],
        *,
        rows: list[dict[str, Any]] | None = None,
        columns: list[dict[str, str]] | None = None,
        include_counts: bool = False,
    ) -> dict[str, Any]:
        result = {
            "id": row["id"],
            "title": row["title"],
            "researchQuestion": row["research_question"],
            "template": row["template"],
            "scope": row["scope"],
            "status": row["status"],
            "error": row.get("error") or "",
            "extractorModel": row.get("extractor_model") or "",
            "createdAt": _iso(row.get("created_at")),
            "updatedAt": _iso(row.get("updated_at")),
            "completedAt": _iso(row.get("completed_at")),
        }
        if include_counts:
            result.update(
                {
                    "rowCount": int(row.get("row_count") or len(rows or [])),
                    "verifiedCount": int(row.get("verified_count") or 0),
                    "unverifiedCount": int(row.get("unverified_count") or 0),
                }
            )
        if columns is not None:
            result["columns"] = columns
        if rows is not None:
            result["rows"] = rows
        return result
