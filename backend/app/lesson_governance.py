"""Append-only human review of proposed lessons.

Reviews are tenant-scoped governance evidence. They never change lesson status,
agent manifests, capability grants, or execution authority.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


class LessonReviewError(Exception):
    """Base lesson review error."""


class LessonReviewNotFoundError(LessonReviewError):
    """A lesson does not exist in the caller's tenant."""


class LessonReviewConflictError(LessonReviewError):
    """A reviewer or idempotency key conflicts with an earlier immutable review."""


class LessonReviewValidationError(LessonReviewError):
    """Review input violates the governance contract."""


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _now() -> str:
    return datetime.now(UTC).isoformat()


class LessonReviewService:
    """Persist independent reviewer decisions beside immutable proposed lessons."""

    def __init__(self, database_path: str | Path):
        self.database_path = str(database_path)
        self._memory = self.database_path == ":memory:"
        self._dsn = (
            f"file:agentman-lesson-review-{id(self)}?mode=memory&cache=shared"
            if self._memory else self.database_path
        )
        self._keeper = sqlite3.connect(self._dsn, uri=True, timeout=10) if self._memory else None
        if not self._memory:
            Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)
        self._closed = False
        self._initialize()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._keeper is not None:
            self._keeper.close()
            self._keeper = None

    def _connect(self) -> sqlite3.Connection:
        if self._closed:
            raise RuntimeError("Lesson review store is closed")
        connection = sqlite3.connect(self._dsn, uri=self._memory, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        return connection

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = self._connect()
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connection() as connection:
            if not self._memory:
                connection.execute("PRAGMA journal_mode = WAL")
            connection.execute("""
                CREATE TABLE IF NOT EXISTS learning_lesson_reviews (
                    tenant_id TEXT NOT NULL,
                    review_id TEXT NOT NULL,
                    lesson_id TEXT NOT NULL,
                    reviewer_id TEXT NOT NULL,
                    decision TEXT NOT NULL CHECK(decision IN ('approve', 'reject')),
                    reason TEXT NOT NULL CHECK(length(reason) BETWEEN 10 AND 2000),
                    idempotency_key TEXT NOT NULL,
                    request_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (tenant_id, review_id),
                    UNIQUE (tenant_id, lesson_id, reviewer_id),
                    UNIQUE (tenant_id, idempotency_key),
                    FOREIGN KEY (tenant_id, lesson_id)
                        REFERENCES learning_lessons(tenant_id, lesson_id)
                )
            """)
            connection.execute("""
                CREATE INDEX IF NOT EXISTS idx_lesson_reviews_lookup
                ON learning_lesson_reviews(tenant_id, lesson_id, created_at, review_id)
            """)
            connection.execute("""
                CREATE TRIGGER IF NOT EXISTS learning_lesson_reviews_no_update
                BEFORE UPDATE ON learning_lesson_reviews
                BEGIN
                    SELECT RAISE(ABORT, 'lesson review records are append-only');
                END
            """)
            connection.execute("""
                CREATE TRIGGER IF NOT EXISTS learning_lesson_reviews_no_delete
                BEFORE DELETE ON learning_lesson_reviews
                BEGIN
                    SELECT RAISE(ABORT, 'lesson review records are append-only');
                END
            """)

    @staticmethod
    def _review(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "review_id": row["review_id"],
            "lesson_id": row["lesson_id"],
            "reviewer_id": row["reviewer_id"],
            "decision": row["decision"],
            "reason": row["reason"],
            "created_at": row["created_at"],
        }

    @staticmethod
    def _summary(connection: sqlite3.Connection, lesson_id: str, tenant_id: str) -> dict[str, Any]:
        rows = connection.execute(
            """SELECT * FROM learning_lesson_reviews
            WHERE tenant_id=? AND lesson_id=?
            ORDER BY created_at ASC, review_id ASC""",
            (tenant_id, lesson_id),
        ).fetchall()
        approvals = sum(row["decision"] == "approve" for row in rows)
        rejections = sum(row["decision"] == "reject" for row in rows)
        state = "rejected" if rejections else (
            "approved_for_candidate_review" if approvals >= 2 else "pending"
        )
        return {
            "lesson_id": lesson_id,
            "reviews": [LessonReviewService._review(row) for row in rows],
            "approval_count": approvals,
            "rejection_count": rejections,
            "required_independent_approvals": 2,
            "review_state": state,
            "lesson_status_changed": False,
            "promotion_eligible": False,
            "decision_authority": "review_evidence_only",
        }

    def review(
        self, lesson_id: str, tenant_id: str, reviewer_id: str,
        decision: str, reason: str, idempotency_key: str,
    ) -> dict[str, Any]:
        for name, value, maximum in (
            ("lesson_id", lesson_id, 128),
            ("tenant_id", tenant_id, 128),
            ("reviewer_id", reviewer_id, 256),
            ("idempotency_key", idempotency_key, 128),
        ):
            if not isinstance(value, str) or not value.strip() or len(value) > maximum:
                raise LessonReviewValidationError(f"{name} must contain 1 to {maximum} characters")
        if decision not in {"approve", "reject"}:
            raise LessonReviewValidationError("decision must be approve or reject")
        if not isinstance(reason, str) or not 10 <= len(reason.strip()) <= 2000:
            raise LessonReviewValidationError("reason must contain 10 to 2000 non-whitespace characters")
        reason = reason.strip()
        request = {
            "lesson_id": lesson_id, "reviewer_id": reviewer_id,
            "decision": decision, "reason": reason,
        }
        request_hash = _digest(request)
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            lesson = connection.execute(
                """SELECT created_by FROM learning_lessons
                WHERE tenant_id=? AND lesson_id=?""",
                (tenant_id, lesson_id),
            ).fetchone()
            if lesson is None:
                raise LessonReviewNotFoundError(lesson_id)
            if lesson["created_by"] == reviewer_id:
                raise LessonReviewValidationError("lesson authors cannot review their own lesson")
            replay = connection.execute(
                """SELECT * FROM learning_lesson_reviews
                WHERE tenant_id=? AND idempotency_key=?""",
                (tenant_id, idempotency_key),
            ).fetchone()
            if replay is not None:
                if replay["request_hash"] != request_hash:
                    raise LessonReviewConflictError("Idempotency-Key was used for a different review")
                summary = self._summary(connection, lesson_id, tenant_id)
                return {"review": self._review(replay), "created": False, **summary}
            prior = connection.execute(
                """SELECT review_id FROM learning_lesson_reviews
                WHERE tenant_id=? AND lesson_id=? AND reviewer_id=?""",
                (tenant_id, lesson_id, reviewer_id),
            ).fetchone()
            if prior is not None:
                raise LessonReviewConflictError("A reviewer may submit only one immutable decision per lesson")
            review_id = str(uuid.uuid4())
            created_at = _now()
            connection.execute(
                """INSERT INTO learning_lesson_reviews (
                    tenant_id, review_id, lesson_id, reviewer_id, decision,
                    reason, idempotency_key, request_hash, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (tenant_id, review_id, lesson_id, reviewer_id, decision,
                 reason, idempotency_key, request_hash, created_at),
            )
            row = connection.execute(
                """SELECT * FROM learning_lesson_reviews
                WHERE tenant_id=? AND review_id=?""",
                (tenant_id, review_id),
            ).fetchone()
            summary = self._summary(connection, lesson_id, tenant_id)
        return {"review": self._review(row), "created": True, **summary}

    def get(self, lesson_id: str, tenant_id: str) -> dict[str, Any]:
        if not isinstance(lesson_id, str) or not lesson_id.strip():
            raise LessonReviewValidationError("lesson_id is required")
        with self._connection() as connection:
            lesson = connection.execute(
                "SELECT 1 FROM learning_lessons WHERE tenant_id=? AND lesson_id=?",
                (tenant_id, lesson_id),
            ).fetchone()
            if lesson is None:
                raise LessonReviewNotFoundError(lesson_id)
            return self._summary(connection, lesson_id, tenant_id)
