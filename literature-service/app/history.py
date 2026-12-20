from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any

from .schema_comments import HISTORY_SCHEMA_TABLES, apply_schema_comments

logger = logging.getLogger(__name__)


class HistoryStore:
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
        try:
            with self.connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    """
                    CREATE TABLE IF NOT EXISTS literature_survey_drafts (
                        id TEXT PRIMARY KEY,
                        owner TEXT NOT NULL,
                        topic TEXT NOT NULL,
                        k INTEGER NOT NULL,
                        dry_run BOOLEAN NOT NULL,
                        model TEXT NOT NULL,
                        error TEXT NOT NULL DEFAULT '',
                        draft_markdown TEXT NOT NULL,
                        prompt_for_copy TEXT NOT NULL,
                        structured JSONB NOT NULL,
                        papers JSONB NOT NULL,
                        scope TEXT NOT NULL DEFAULT 'personal',
                        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                    )
                    """
                )
                cursor.execute(
                    "ALTER TABLE literature_survey_drafts "
                    "ADD COLUMN IF NOT EXISTS scope TEXT NOT NULL DEFAULT 'personal'"
                )
                cursor.execute(
                    "CREATE INDEX IF NOT EXISTS idx_literature_survey_owner_created "
                    "ON literature_survey_drafts (owner, created_at DESC)"
                )
                apply_schema_comments(cursor, HISTORY_SCHEMA_TABLES)
            self.available = True
            self.last_error = ""
            return True
        except Exception as exc:
            self.available = False
            self.last_error = str(exc)
            logger.warning("Postgres history unavailable: %s", exc)
            return False

    def save(
        self,
        *,
        owner: str,
        topic: str,
        k: int,
        draft: dict[str, Any],
    ) -> str:
        from psycopg.types.json import Jsonb

        draft_id = uuid.uuid4().hex
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO literature_survey_drafts
                    (id, owner, topic, k, dry_run, model, error, draft_markdown,
                     prompt_for_copy, structured, papers, scope)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    draft_id,
                    owner,
                    topic,
                    k,
                    bool(draft.get("dryRun", True)),
                    str(draft.get("model", "")),
                    str(draft.get("error", "")),
                    str(draft.get("draftMarkdown", "")),
                    str(draft.get("promptForCopy", "")),
                    Jsonb(draft.get("structured", {})),
                    Jsonb(draft.get("papers", [])),
                    str(draft.get("scope") or "personal"),
                ),
            )
        return draft_id

    def list(self, *, owner: str, limit: int = 20) -> list[dict[str, Any]]:
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, topic, k, dry_run, model, error,
                       LEFT(draft_markdown, 420) AS preview, scope, created_at
                FROM literature_survey_drafts
                WHERE owner = %s
                ORDER BY created_at DESC
                LIMIT %s
                """,
                (owner, max(1, min(limit, 50))),
            )
            rows = cursor.fetchall()
        return [
            {
                "id": row[0],
                "topic": row[1],
                "k": row[2],
                "dryRun": row[3],
                "model": row[4],
                "error": row[5],
                "preview": row[6],
                "scope": row[7] or "personal",
                "createdAt": row[8].isoformat() if row[8] else None,
            }
            for row in rows
        ]

    def get(self, *, owner: str, draft_id: str) -> dict[str, Any] | None:
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, owner, topic, k, dry_run, model, error,
                       draft_markdown, prompt_for_copy, structured, papers, scope, created_at
                FROM literature_survey_drafts
                WHERE owner = %s AND id = %s
                """,
                (owner, draft_id),
            )
            row = cursor.fetchone()
        if row is None:
            return None
        return {
            "id": row[0],
            "topic": row[2],
            "k": row[3],
            "dryRun": row[4],
            "model": row[5],
            "error": row[6],
            "draftMarkdown": row[7],
            "promptForCopy": row[8],
            "structured": row[9],
            "papers": row[10],
            "scope": row[11] or "personal",
            "createdAt": row[12].isoformat() if row[12] else None,
        }
