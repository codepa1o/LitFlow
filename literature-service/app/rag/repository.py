from __future__ import annotations

import hashlib
import json
import logging
import math
import re
import uuid
from datetime import datetime
from typing import Any

from .models import DocumentChunk

logger = logging.getLogger(__name__)

_TOKEN_TERM_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{1,}|[\u4e00-\u9fff]{2,}")


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _vector_literal(vector: list[float] | tuple[float, ...]) -> str:
    values: list[str] = []
    for raw in vector:
        value = float(raw)
        if not math.isfinite(value):
            raise ValueError("embedding contains a non-finite value")
        values.append(f"{value:.8f}")
    return "[" + ",".join(values) + "]"


def _query_terms(query: str) -> list[str]:
    terms: list[str] = []
    for raw in _TOKEN_TERM_RE.findall(query or ""):
        term = raw.strip().lower()
        if term and term not in terms:
            terms.append(term)
        if len(terms) >= 8:
            break
    return terms


def summarize_job_progress(
    latest_statuses: list[str],
    total: int,
) -> dict[str, int]:
    """汇总每篇论文最近一次索引任务的状态，供工作台实时显示进度。"""
    counts = {
        "succeeded": 0,
        "failed": 0,
        "running": 0,
        "queued": 0,
        "retry_wait": 0,
    }
    for status in latest_statuses:
        if status in counts:
            counts[status] += 1
    normalized_total = max(int(total), len(latest_statuses), 0)
    completed = counts["succeeded"] + counts["failed"]
    active = counts["running"] + counts["queued"] + counts["retry_wait"]
    return {
        "total": normalized_total,
        "completed": completed,
        "succeeded": counts["succeeded"],
        "failed": counts["failed"],
        "running": counts["running"],
        "queued": counts["queued"],
        "retryWait": counts["retry_wait"],
        "active": active,
        "notStarted": max(0, normalized_total - len(latest_statuses)),
    }


class RagRepository:
    """负责 RAG 文档、任务、chunk 与证据的 PostgreSQL 持久化和召回。"""

    def __init__(self, database_url: str, *, embedding_dim: int = 1024) -> None:
        self.database_url = (database_url or "").strip()
        self.embedding_dim = max(64, min(int(embedding_dim), 4096))
        self.available = False
        self.last_error = ""

    def connect(self):
        import psycopg

        return psycopg.connect(self.database_url, connect_timeout=4)

    def ensure_schema(self) -> bool:
        if not self.database_url:
            self.available = False
            return False
        core_statements = (
            "CREATE EXTENSION IF NOT EXISTS vector",
            "CREATE SCHEMA IF NOT EXISTS rag",
            """
            CREATE TABLE IF NOT EXISTS rag.documents (
                paper_id TEXT PRIMARY KEY,
                owner_user_id TEXT,
                source_type TEXT NOT NULL DEFAULT 'abstract_fallback',
                source_url TEXT NOT NULL DEFAULT '',
                storage_path TEXT NOT NULL DEFAULT '',
                sha256 TEXT NOT NULL DEFAULT '',
                content_hash TEXT NOT NULL DEFAULT '',
                parser TEXT NOT NULL DEFAULT '',
                parser_version TEXT NOT NULL DEFAULT '',
                embedding_model TEXT NOT NULL DEFAULT '',
                embedding_dim INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'pending',
                error TEXT NOT NULL DEFAULT '',
                attempts INTEGER NOT NULL DEFAULT 0,
                indexed_at TIMESTAMPTZ,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """,
            "CREATE INDEX IF NOT EXISTS rag_documents_status_idx "
            "ON rag.documents (status)",
            """
            CREATE TABLE IF NOT EXISTS rag.jobs (
                id TEXT PRIMARY KEY,
                paper_id TEXT NOT NULL,
                job_type TEXT NOT NULL DEFAULT 'index_document',
                status TEXT NOT NULL DEFAULT 'queued',
                payload JSONB NOT NULL DEFAULT '{}'::jsonb,
                priority INTEGER NOT NULL DEFAULT 100,
                attempts INTEGER NOT NULL DEFAULT 0,
                max_attempts INTEGER NOT NULL DEFAULT 8,
                progress INTEGER NOT NULL DEFAULT 0,
                error TEXT NOT NULL DEFAULT '',
                result JSONB NOT NULL DEFAULT '{}'::jsonb,
                available_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                started_at TIMESTAMPTZ,
                finished_at TIMESTAMPTZ
            )
            """,
            "CREATE INDEX IF NOT EXISTS rag_jobs_claim_idx "
            "ON rag.jobs (status, priority, available_at, created_at)",
            "CREATE UNIQUE INDEX IF NOT EXISTS rag_jobs_active_unique "
            "ON rag.jobs (paper_id, job_type) "
            "WHERE status IN ('queued', 'running', 'retry_wait')",
            f"""
            CREATE TABLE IF NOT EXISTS rag.chunks (
                id TEXT PRIMARY KEY,
                paper_id TEXT NOT NULL
                    REFERENCES rag.documents(paper_id) ON DELETE CASCADE,
                chunk_index INTEGER NOT NULL,
                content TEXT NOT NULL,
                token_count INTEGER NOT NULL DEFAULT 0,
                page_start INTEGER,
                page_end INTEGER,
                section TEXT NOT NULL DEFAULT '',
                subsection TEXT NOT NULL DEFAULT '',
                char_start INTEGER NOT NULL DEFAULT 0,
                char_end INTEGER NOT NULL DEFAULT 0,
                content_hash TEXT NOT NULL DEFAULT '',
                metadata JSONB NOT NULL DEFAULT '{{}}'::jsonb,
                embedding vector({self.embedding_dim}) NOT NULL,
                embedding_model TEXT NOT NULL DEFAULT '',
                embedding_dim INTEGER NOT NULL DEFAULT 0,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                UNIQUE (paper_id, chunk_index)
            )
            """,
            "CREATE INDEX IF NOT EXISTS rag_chunks_paper_idx "
            "ON rag.chunks (paper_id, chunk_index)",
            "CREATE INDEX IF NOT EXISTS rag_chunks_fts_idx "
            "ON rag.chunks USING GIN "
            "(to_tsvector('simple', coalesce(content, '')))",
            "COMMENT ON SCHEMA rag IS '论文全文 RAG 存储、索引任务与可追溯证据。'",
            "COMMENT ON TABLE rag.documents IS "
            "'论文全文文档状态表，记录解析器、内容哈希、索引模型与失败重试信息。'",
            "COMMENT ON COLUMN rag.documents.paper_id IS "
            "'关联 literature_papers.id；同一篇论文在共享索引中只保存一份。'",
            "COMMENT ON COLUMN rag.documents.owner_user_id IS "
            "'私有上传所有者；公共或共享索引论文为空，表示按用户文献库权限过滤。'",
            "COMMENT ON COLUMN rag.documents.source_type IS "
            "'文档来源：open_access_pdf、upload 或 abstract_fallback。'",
            "COMMENT ON COLUMN rag.documents.content_hash IS "
            "'论文元数据内容哈希，用于判断是否需要重新索引。'",
            "COMMENT ON COLUMN rag.documents.embedding_model IS "
            "'生成当前向量所用的模型标识，切换模型后必须重建索引。'",
            "COMMENT ON TABLE rag.jobs IS "
            "'RAG 异步索引任务表，支持排队、重试、恢复与失败状态。'",
            "COMMENT ON COLUMN rag.jobs.job_type IS "
            "'任务类型：index_document 或 delete_document。'",
            "COMMENT ON COLUMN rag.jobs.payload IS "
            "'任务附加参数，如强制重建、上传文件路径和所有者。'",
            "COMMENT ON TABLE rag.chunks IS "
            "'论文全文与摘要证据切块表，保存页码、章节、字符区间和 pgvector 向量。'",
            "COMMENT ON COLUMN rag.chunks.page_start IS "
            "'证据片段起始页码（1 开始）；摘要回退时为空。'",
            "COMMENT ON COLUMN rag.chunks.section IS "
            "'证据片段所属章节，用于引用展示和提示词上下文。'",
            "COMMENT ON COLUMN rag.chunks.embedding IS "
            "'BGE-M3 或显式离线降级模型生成的归一化向量。'",
        )
        optional_statements = (
            "CREATE INDEX IF NOT EXISTS rag_chunks_embedding_hnsw_idx "
            "ON rag.chunks USING hnsw (embedding vector_cosine_ops)",
        )
        try:
            with self.connect() as connection, connection.cursor() as cursor:
                for statement in core_statements:
                    cursor.execute(statement)
                for statement in optional_statements:
                    try:
                        cursor.execute(statement)
                    except Exception as exc:
                        logger.warning("RAG optional index creation skipped: %s", exc)
            self.available = True
            self.last_error = ""
            return True
        except Exception as exc:
            self.available = False
            self.last_error = str(exc)
            logger.warning("RAG schema initialization failed: %s", exc)
            return False

    def enqueue_job(
        self,
        paper_id: str,
        *,
        job_type: str = "index_document",
        payload: dict[str, Any] | None = None,
        priority: int = 100,
        max_attempts: int = 8,
    ) -> str:
        from psycopg.types.json import Jsonb

        if not self.available:
            raise RuntimeError("RAG repository is not available")
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id FROM rag.jobs
                WHERE paper_id = %s AND job_type = %s
                  AND status IN ('queued', 'running', 'retry_wait')
                LIMIT 1
                """,
                (paper_id, job_type),
            )
            row = cursor.fetchone()
            if row:
                return str(row[0])
            job_id = uuid.uuid4().hex
            try:
                cursor.execute(
                    """
                    INSERT INTO rag.jobs
                        (id, paper_id, job_type, status, payload, priority, max_attempts)
                    VALUES (%s, %s, %s, 'queued', %s, %s, %s)
                    """,
                    (
                        job_id,
                        paper_id,
                        job_type,
                        Jsonb(payload or {}),
                        int(priority),
                        max(1, min(int(max_attempts), 20)),
                    ),
                )
            except Exception as exc:
                # 并发入队时由部分唯一索引兜底，返回已存在的任务。
                if "rag_jobs_active_unique" not in str(exc):
                    raise
                cursor.execute(
                    """
                    SELECT id FROM rag.jobs
                    WHERE paper_id = %s AND job_type = %s
                      AND status IN ('queued', 'running', 'retry_wait')
                    LIMIT 1
                    """,
                    (paper_id, job_type),
                )
                row = cursor.fetchone()
                if not row:
                    raise
                return str(row[0])
        return job_id

    def enqueue_jobs(
        self,
        paper_ids: list[str],
        *,
        job_type: str = "index_document",
        payload: dict[str, Any] | None = None,
        priority: int = 100,
        max_attempts: int = 8,
    ) -> dict[str, Any]:
        from psycopg.types.json import Jsonb

        if not self.available:
            raise RuntimeError("RAG repository is not available")
        unique_ids = list(dict.fromkeys(str(item) for item in paper_ids if str(item).strip()))
        queued = 0
        existing = 0
        job_ids: list[str] = []
        with self.connect() as connection, connection.cursor() as cursor:
            for paper_id in unique_ids:
                cursor.execute(
                    """
                    SELECT id FROM rag.jobs
                    WHERE paper_id = %s AND job_type = %s
                      AND status IN ('queued', 'running', 'retry_wait')
                    LIMIT 1
                    """,
                    (paper_id, job_type),
                )
                row = cursor.fetchone()
                if row:
                    existing += 1
                    job_ids.append(str(row[0]))
                    continue
                job_id = uuid.uuid4().hex
                cursor.execute(
                    """
                    INSERT INTO rag.jobs
                        (id, paper_id, job_type, status, payload, priority, max_attempts)
                    VALUES (%s, %s, %s, 'queued', %s, %s, %s)
                    """,
                    (
                        job_id,
                        paper_id,
                        job_type,
                        Jsonb(payload or {}),
                        int(priority),
                        max(1, min(int(max_attempts), 20)),
                    ),
                )
                queued += 1
                job_ids.append(job_id)
        return {"queued": queued, "existing": existing, "jobIds": job_ids}

    @staticmethod
    def _job_from_row(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": row.get("id"),
            "paperId": row.get("paper_id"),
            "jobType": row.get("job_type"),
            "status": row.get("status"),
            "payload": row.get("payload") or {},
            "priority": row.get("priority"),
            "attempts": row.get("attempts"),
            "maxAttempts": row.get("max_attempts"),
            "progress": row.get("progress"),
            "error": row.get("error") or "",
            "result": row.get("result") or {},
            "createdAt": _iso(row.get("created_at")),
            "startedAt": _iso(row.get("started_at")),
            "finishedAt": _iso(row.get("finished_at")),
            "availableAt": _iso(row.get("available_at")),
        }

    def claim_job(self) -> dict[str, Any] | None:
        from psycopg.rows import dict_row

        if not self.available:
            return None
        with self.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                """
                WITH next_job AS (
                    SELECT id FROM rag.jobs
                    WHERE status = 'queued'
                       OR (status = 'retry_wait' AND available_at <= NOW())
                    ORDER BY priority ASC, created_at ASC
                    LIMIT 1
                    FOR UPDATE SKIP LOCKED
                )
                UPDATE rag.jobs j
                SET status = 'running',
                    started_at = NOW(),
                    attempts = j.attempts + 1,
                    error = ''
                FROM next_job
                WHERE j.id = next_job.id
                RETURNING j.*
                """
            )
            row = cursor.fetchone()
        return self._job_from_row(row) if row else None

    def finish_job(self, job_id: str, *, result: dict[str, Any] | None = None) -> None:
        from psycopg.types.json import Jsonb

        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE rag.jobs
                SET status = 'succeeded',
                    result = %s,
                    error = '',
                    progress = 100,
                    finished_at = NOW()
                WHERE id = %s
                """,
                (Jsonb(result or {}), job_id),
            )

    def fail_job(
        self,
        job_id: str,
        error: str,
        *,
        retry_base_seconds: float = 15.0,
    ) -> str:
        message = str(error or "unknown RAG job error")[:3000]
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT attempts, max_attempts FROM rag.jobs WHERE id = %s",
                (job_id,),
            )
            row = cursor.fetchone()
            if not row:
                return "failed"
            attempts, max_attempts = int(row[0] or 0), int(row[1] or 1)
            if attempts >= max_attempts:
                cursor.execute(
                    """
                    UPDATE rag.jobs
                    SET status = 'failed', error = %s, finished_at = NOW()
                    WHERE id = %s
                    """,
                    (message, job_id),
                )
                return "failed"
            delay = min(600.0, max(1.0, float(retry_base_seconds)) * (2 ** max(0, attempts - 1)))
            cursor.execute(
                """
                UPDATE rag.jobs
                SET status = 'retry_wait',
                    error = %s,
                    available_at = NOW() + (%s * INTERVAL '1 second')
                WHERE id = %s
                """,
                (message, delay, job_id),
            )
            return "retry_wait"

    def requeue_stale_jobs(self, max_age_minutes: int = 30) -> int:
        if not self.available:
            return 0
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE rag.jobs
                SET status = 'queued',
                    started_at = NULL,
                    error = CASE
                        WHEN error = '' THEN 'RAG worker interrupted; job requeued'
                        ELSE error || '; RAG worker interrupted; job requeued'
                    END
                WHERE status = 'running'
                  AND started_at < NOW() - make_interval(mins => %s)
                RETURNING id
                """,
                (max(1, int(max_age_minutes)),),
            )
            return len(cursor.fetchall())

    def get_paper_source(self, paper_id: str) -> dict[str, Any] | None:
        from psycopg.rows import dict_row

        if not self.available:
            return None
        with self.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                """
                SELECT id, title, abstract, authors, year, url, pdf_url, doi,
                       venue, citations, content_hash
                FROM literature_papers
                WHERE id = %s
                """,
                (paper_id,),
            )
            row = cursor.fetchone()
        return dict(row) if row else None

    def get_document(self, paper_id: str) -> dict[str, Any] | None:
        from psycopg.rows import dict_row

        if not self.available:
            return None
        with self.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                "SELECT * FROM rag.documents WHERE paper_id = %s",
                (paper_id,),
            )
            row = cursor.fetchone()
        if not row:
            return None
        result = dict(row)
        for key in ("indexed_at", "created_at", "updated_at"):
            result[key] = _iso(result.get(key))
        return result

    def update_document(self, paper_id: str, **fields: Any) -> None:
        allowed = {
            "owner_user_id",
            "source_type",
            "source_url",
            "storage_path",
            "sha256",
            "content_hash",
            "parser",
            "parser_version",
            "embedding_model",
            "embedding_dim",
            "status",
            "error",
            "attempts",
            "indexed_at",
        }
        updates = {key: value for key, value in fields.items() if key in allowed}
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO rag.documents (paper_id) VALUES (%s) "
                "ON CONFLICT (paper_id) DO NOTHING",
                (paper_id,),
            )
            if not updates:
                return
            assignments: list[str] = []
            values: list[Any] = []
            for key, value in updates.items():
                if key == "indexed_at" and value is True:
                    assignments.append("indexed_at = NOW()")
                    continue
                assignments.append(f"{key} = %s")
                values.append(value)
            assignments.append("updated_at = NOW()")
            values.append(paper_id)
            cursor.execute(
                f"UPDATE rag.documents SET {', '.join(assignments)} WHERE paper_id = %s",
                values,
            )

    def replace_document_chunks(
        self,
        paper_id: str,
        *,
        document_fields: dict[str, Any],
        chunks: list[DocumentChunk],
        embeddings: list[list[float]],
        embedding_model: str,
        embedding_dim: int,
    ) -> int:
        from psycopg.types.json import Jsonb

        if len(chunks) != len(embeddings):
            raise ValueError("chunk and embedding counts do not match")
        allowed = {
            "owner_user_id",
            "source_type",
            "source_url",
            "storage_path",
            "sha256",
            "content_hash",
            "parser",
            "parser_version",
            "embedding_model",
            "embedding_dim",
            "status",
            "error",
            "attempts",
        }
        fields = {key: value for key, value in document_fields.items() if key in allowed}
        fields.update(
            {
                "embedding_model": embedding_model,
                "embedding_dim": embedding_dim,
                "status": "indexed",
                "error": "",
            }
        )
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO rag.documents (paper_id) VALUES (%s) "
                "ON CONFLICT (paper_id) DO NOTHING",
                (paper_id,),
            )
            assignments = [f"{key} = %s" for key in fields]
            values = list(fields.values())
            assignments.extend(["updated_at = NOW()", "indexed_at = NOW()"])
            values.append(paper_id)
            cursor.execute(
                f"UPDATE rag.documents SET {', '.join(assignments)} WHERE paper_id = %s",
                values,
            )
            cursor.execute("DELETE FROM rag.chunks WHERE paper_id = %s", (paper_id,))
            for chunk, embedding in zip(chunks, embeddings, strict=True):
                chunk_id = "ch-" + hashlib.sha1(
                    f"{paper_id}|{chunk.index}|{chunk.content_hash}".encode("utf-8")
                ).hexdigest()[:24]
                cursor.execute(
                    """
                    INSERT INTO rag.chunks
                        (id, paper_id, chunk_index, content, token_count,
                         page_start, page_end, section, subsection,
                         char_start, char_end, content_hash, metadata,
                         embedding, embedding_model, embedding_dim)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                            %s::vector, %s, %s)
                    """,
                    (
                        chunk_id,
                        paper_id,
                        chunk.index,
                        chunk.content,
                        chunk.token_count,
                        chunk.page_start,
                        chunk.page_end,
                        chunk.section[:500],
                        chunk.subsection[:500],
                        chunk.char_start,
                        chunk.char_end,
                        chunk.content_hash,
                        Jsonb(chunk.metadata or {}),
                        _vector_literal(embedding),
                        embedding_model,
                        embedding_dim,
                    ),
                )
        return len(chunks)

    def delete_document(self, paper_id: str) -> dict[str, Any]:
        from psycopg.rows import dict_row

        with self.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                "SELECT storage_path, sha256 FROM rag.documents WHERE paper_id = %s",
                (paper_id,),
            )
            row = cursor.fetchone()
            cursor.execute("DELETE FROM rag.documents WHERE paper_id = %s", (paper_id,))
            cursor.execute(
                """
                DELETE FROM rag.jobs
                WHERE paper_id = %s AND status IN ('queued', 'retry_wait')
                """,
                (paper_id,),
            )
        return dict(row) if row else {"storage_path": "", "sha256": ""}

    @staticmethod
    def _chunk_from_row(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "chunkId": row.get("id"),
            "paperId": row.get("paper_id"),
            "chunkIndex": row.get("chunk_index"),
            "quote": row.get("content"),
            "content": row.get("content"),
            "tokenCount": row.get("token_count"),
            "pageStart": row.get("page_start"),
            "pageEnd": row.get("page_end"),
            "section": row.get("section") or "",
            "subsection": row.get("subsection") or "",
            "charStart": row.get("char_start"),
            "charEnd": row.get("char_end"),
            "contentHash": row.get("content_hash") or "",
            "embeddingModel": row.get("embedding_model") or "",
            "vectorScore": float(row.get("vector_score") or 0.0),
            "lexicalScore": float(row.get("lexical_score") or 0.0),
            "title": row.get("title") or "",
            "authors": row.get("authors") or "",
            "year": row.get("year"),
            "venue": row.get("venue") or "",
            "url": row.get("url") or "",
            "pdfUrl": row.get("pdf_url") or "",
            "doi": row.get("doi") or "",
            "citations": row.get("citations") or 0,
            "sourceType": row.get("source_type") or "",
            "metadata": row.get("metadata") or {},
        }

    def _scope_clause(
        self,
        scope: str,
        viewer_user_id: str | None,
    ) -> tuple[str, list[Any]]:
        if scope == "public":
            return "AND d.owner_user_id IS NULL", []
        if scope not in {"personal", "all"}:
            raise ValueError(f"unsupported RAG scope: {scope}")
        if viewer_user_id:
            return "AND (d.owner_user_id IS NULL OR d.owner_user_id = %s)", [viewer_user_id]
        return "AND d.owner_user_id IS NULL", []

    def vector_search(
        self,
        query_embedding: list[float],
        paper_ids: list[str],
        *,
        limit: int,
        scope: str = "personal",
        viewer_user_id: str | None = None,
    ) -> list[dict[str, Any]]:
        from psycopg.rows import dict_row

        if not self.available or not paper_ids:
            return []
        scope_sql, scope_params = self._scope_clause(scope, viewer_user_id)
        vector = _vector_literal(query_embedding)
        sql = f"""
            SELECT c.id, c.paper_id, c.chunk_index, c.content, c.token_count,
                   c.page_start, c.page_end, c.section, c.subsection,
                   c.char_start, c.char_end, c.content_hash, c.metadata,
                   c.embedding_model,
                   1 - (c.embedding <=> %s::vector) AS vector_score,
                   0.0::double precision AS lexical_score,
                   p.title, p.authors, p.year, p.venue, p.url, p.pdf_url,
                   p.doi, p.citations, d.source_type
            FROM rag.chunks c
            JOIN rag.documents d ON d.paper_id = c.paper_id
            JOIN literature_papers p ON p.id = c.paper_id
            WHERE c.paper_id = ANY(%s) {scope_sql}
            ORDER BY c.embedding <=> %s::vector ASC
            LIMIT %s
        """
        params: list[Any] = [vector, paper_ids, *scope_params, vector, max(1, int(limit))]
        with self.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(sql, params)
            rows = cursor.fetchall()
        return [self._chunk_from_row(row) for row in rows]

    def lexical_search(
        self,
        query: str,
        paper_ids: list[str],
        *,
        limit: int,
        scope: str = "personal",
        viewer_user_id: str | None = None,
    ) -> list[dict[str, Any]]:
        from psycopg.rows import dict_row

        cleaned = (query or "").strip()
        if not self.available or not paper_ids or not cleaned:
            return []
        scope_sql, scope_params = self._scope_clause(scope, viewer_user_id)
        base_select = f"""
            SELECT c.id, c.paper_id, c.chunk_index, c.content, c.token_count,
                   c.page_start, c.page_end, c.section, c.subsection,
                   c.char_start, c.char_end, c.content_hash, c.metadata,
                   c.embedding_model,
                   0.0::double precision AS vector_score,
                   ts_rank_cd(
                       to_tsvector('simple', coalesce(p.title, '') || ' ' || c.content),
                       q.query_text
                   ) AS lexical_score,
                   p.title, p.authors, p.year, p.venue, p.url, p.pdf_url,
                   p.doi, p.citations, d.source_type
            FROM rag.chunks c
            JOIN rag.documents d ON d.paper_id = c.paper_id
            JOIN literature_papers p ON p.id = c.paper_id
            CROSS JOIN (SELECT plainto_tsquery('simple', %s) AS query_text) q
            WHERE c.paper_id = ANY(%s)
              AND q.query_text <> ''::tsquery
              AND to_tsvector('simple', coalesce(p.title, '') || ' ' || c.content)
                  @@ q.query_text
              {scope_sql}
            ORDER BY lexical_score DESC, p.citations DESC, c.chunk_index ASC
            LIMIT %s
        """
        params: list[Any] = [
            cleaned[:500],
            paper_ids,
            *scope_params,
            max(1, int(limit)),
        ]
        with self.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(base_select, params)
            rows = cursor.fetchall()
            if rows:
                return [self._chunk_from_row(row) for row in rows]

            terms = _query_terms(cleaned)
            if not terms:
                return []
            like_clauses: list[str] = []
            like_params: list[Any] = []
            for term in terms:
                like = f"%{term.replace('%', '').replace('_', '')}%"
                like_clauses.append("(c.content ILIKE %s OR p.title ILIKE %s)")
                like_params.extend([like, like])
            fallback_sql = f"""
                SELECT c.id, c.paper_id, c.chunk_index, c.content, c.token_count,
                       c.page_start, c.page_end, c.section, c.subsection,
                       c.char_start, c.char_end, c.content_hash, c.metadata,
                       c.embedding_model,
                       0.0::double precision AS vector_score,
                       (1.0 / (1.0 + c.chunk_index))::double precision AS lexical_score,
                       p.title, p.authors, p.year, p.venue, p.url, p.pdf_url,
                       p.doi, p.citations, d.source_type
                FROM rag.chunks c
                JOIN rag.documents d ON d.paper_id = c.paper_id
                JOIN literature_papers p ON p.id = c.paper_id
                WHERE c.paper_id = ANY(%s)
                  AND ({' OR '.join(like_clauses)})
                  {scope_sql}
                ORDER BY p.citations DESC, c.chunk_index ASC
                LIMIT %s
            """
            cursor.execute(
                fallback_sql,
                [paper_ids, *like_params, *scope_params, max(1, int(limit))],
            )
            rows = cursor.fetchall()
        return [self._chunk_from_row(row) for row in rows]

    def list_documents(self, paper_ids: list[str] | None) -> list[dict[str, Any]]:
        from psycopg.rows import dict_row

        if not self.available:
            return []
        with self.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            if paper_ids is None:
                cursor.execute(
                    """
                    SELECT paper_id, owner_user_id, source_type, source_url,
                           storage_path, sha256, content_hash, parser,
                           parser_version, embedding_model, embedding_dim,
                           status, error, attempts, indexed_at, updated_at
                    FROM rag.documents
                    ORDER BY paper_id
                    """
                )
            else:
                cursor.execute(
                    """
                    SELECT paper_id, owner_user_id, source_type, source_url,
                           storage_path, sha256, content_hash, parser,
                           parser_version, embedding_model, embedding_dim,
                           status, error, attempts, indexed_at, updated_at
                    FROM rag.documents
                    WHERE paper_id = ANY(%s)
                    ORDER BY paper_id
                    """,
                    (paper_ids,),
                )
            rows = cursor.fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["paperId"] = item.pop("paper_id")
            item["ownerUserId"] = item.pop("owner_user_id")
            item["sourceType"] = item.pop("source_type")
            item["sourceUrl"] = item.pop("source_url")
            item["storagePath"] = item.pop("storage_path")
            item["contentHash"] = item.pop("content_hash")
            item["parserVersion"] = item.pop("parser_version")
            item["embeddingModel"] = item.pop("embedding_model")
            item["embeddingDim"] = item.pop("embedding_dim")
            item["indexedAt"] = _iso(item.pop("indexed_at"))
            item["updatedAt"] = _iso(item.pop("updated_at"))
            result.append(item)
        return result

    def status_summary(self, paper_ids: list[str] | None) -> dict[str, Any]:
        documents = self.list_documents(paper_ids)
        total = (
            len(documents)
            if paper_ids is None
            else len(dict.fromkeys(paper_ids))
        )
        counts: dict[str, int] = {
            "indexed": 0,
            "pending": 0,
            "downloading": 0,
            "parsing": 0,
            "indexing": 0,
            "failed": 0,
            "skipped": 0,
            "notIndexed": 0,
        }
        for document in documents:
            status = str(document.get("status") or "pending")
            counts[status] = counts.get(status, 0) + 1
        counts["notIndexed"] = (
            0 if paper_ids is None else max(0, total - len(documents))
        )
        return {
            "totalPapers": total,
            "documents": len(documents),
            "counts": counts,
        }

    def all_known_paper_ids(self) -> list[str]:
        if not self.available:
            return []
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT id FROM literature_papers ORDER BY id")
            return [str(row[0]) for row in cursor.fetchall()]

    def job_summary(self, paper_ids: list[str] | None = None) -> dict[str, Any]:
        from psycopg.rows import dict_row

        if not self.available:
            return {
                "counts": {},
                "total": 0,
                "recent": [],
                "progress": summarize_job_progress([], 0),
            }
        with self.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            params: list[Any] = []
            where = ""
            if paper_ids is not None:
                where = "WHERE paper_id = ANY(%s)"
                params.append(paper_ids)
            cursor.execute(
                f"SELECT status, COUNT(*) AS total FROM rag.jobs {where} GROUP BY status",
                params,
            )
            counts = {
                str(row["status"]): int(row["total"])
                for row in cursor.fetchall()
            }
            cursor.execute(
                f"""
                SELECT * FROM rag.jobs {where}
                ORDER BY created_at DESC LIMIT 20
                """,
                params,
            )
            recent = [self._job_from_row(row) for row in cursor.fetchall()]
            latest_where = "WHERE job_type = 'index_document'"
            latest_params: list[Any] = []
            if paper_ids is not None:
                latest_where += " AND paper_id = ANY(%s)"
                latest_params.append(paper_ids)
            cursor.execute(
                f"""
                SELECT status, COUNT(*) AS total
                FROM (
                    SELECT DISTINCT ON (paper_id) status
                    FROM rag.jobs
                    {latest_where}
                    ORDER BY paper_id, created_at DESC, id DESC
                ) latest
                GROUP BY status
                """,
                latest_params,
            )
            latest_rows = cursor.fetchall()
            latest_statuses = [
                str(status)
                for row in latest_rows
                for status in [row["status"]] * int(row["total"])
            ]
        total_papers = (
            len(dict.fromkeys(str(item) for item in paper_ids))
            if paper_ids is not None
            else len(latest_statuses)
        )
        return {
            "counts": counts,
            "total": sum(counts.values()),
            "recent": recent,
            "progress": summarize_job_progress(latest_statuses, total_papers),
        }
