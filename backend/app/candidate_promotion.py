"""Dual-control promotion of execution-verified immutable agent candidates.

Comparison records remain advisory. This service is the only path that may
advance the tenant-scoped active-version pointer, and only after two
independent reviewers approve an execution-verified improvement.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from collections.abc import Iterator
from typing import Any


class CandidatePromotionError(Exception):
    """Base promotion governance error."""


class CandidatePromotionNotFoundError(CandidatePromotionError):
    """A comparison or promotion is not visible in this tenant."""


class CandidatePromotionConflictError(CandidatePromotionError):
    """Immutable request, reviewer, or active-version state conflicts."""


class CandidatePromotionValidationError(CandidatePromotionError):
    """Promotion evidence or review input is invalid."""


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _now() -> str:
    return datetime.now(UTC).isoformat()


class CandidatePromotionService:
    """Persist comparison-gated requests, independent reviews and active-version history."""

    def __init__(self, database_path: str | Path):
        self.database_path = str(database_path)
        self._memory = self.database_path == ":memory:"
        self._dsn = (
            f"file:agentman-candidate-promotion-{id(self)}?mode=memory&cache=shared"
            if self._memory else self.database_path
        )
        if not self._memory:
            Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)
        self._keeper = sqlite3.connect(self._dsn, uri=True, timeout=10) if self._memory else None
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
            raise RuntimeError("Candidate promotion store is closed")
        connection = sqlite3.connect(self._dsn, uri=self._memory, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        return connection

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = self._connect()
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connection() as connection:
            if not self._memory:
                connection.execute("PRAGMA journal_mode = WAL")
            connection.execute("""
                CREATE TABLE IF NOT EXISTS agent_candidate_promotions (
                    tenant_id TEXT NOT NULL,
                    promotion_id TEXT NOT NULL,
                    comparison_id TEXT NOT NULL,
                    agent_id TEXT NOT NULL,
                    parent_version TEXT NOT NULL,
                    candidate_version TEXT NOT NULL,
                    parent_content_hash TEXT NOT NULL,
                    candidate_content_hash TEXT NOT NULL,
                    requested_by TEXT NOT NULL,
                    request_hash TEXT NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('pending', 'rejected', 'activated')),
                    created_at TEXT NOT NULL,
                    activated_at TEXT,
                    PRIMARY KEY (tenant_id, promotion_id),
                    UNIQUE (tenant_id, comparison_id),
                    FOREIGN KEY (tenant_id) REFERENCES tenants(tenant_id),
                    FOREIGN KEY (tenant_id, comparison_id)
                        REFERENCES agent_experiment_comparisons(tenant_id, comparison_id)
                )
            """)
            connection.execute("""
                CREATE TABLE IF NOT EXISTS agent_candidate_promotion_reviews (
                    tenant_id TEXT NOT NULL,
                    review_id TEXT NOT NULL,
                    promotion_id TEXT NOT NULL,
                    reviewer_id TEXT NOT NULL,
                    decision TEXT NOT NULL CHECK(decision IN ('approve', 'reject')),
                    reason TEXT NOT NULL CHECK(length(reason) BETWEEN 10 AND 2000),
                    idempotency_key TEXT NOT NULL,
                    request_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (tenant_id, review_id),
                    UNIQUE (tenant_id, promotion_id, reviewer_id),
                    UNIQUE (tenant_id, idempotency_key),
                    FOREIGN KEY (tenant_id, promotion_id)
                        REFERENCES agent_candidate_promotions(tenant_id, promotion_id)
                )
            """)
            connection.execute("""
                CREATE TABLE IF NOT EXISTS agent_active_versions (
                    tenant_id TEXT NOT NULL,
                    agent_id TEXT NOT NULL,
                    version TEXT NOT NULL,
                    content_hash TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    updated_by TEXT NOT NULL,
                    PRIMARY KEY (tenant_id, agent_id),
                    FOREIGN KEY (tenant_id, agent_id, version)
                        REFERENCES agent_versions(tenant_id, agent_id, version)
                )
            """)
            connection.execute("""
                CREATE TABLE IF NOT EXISTS agent_version_activation_events (
                    tenant_id TEXT NOT NULL,
                    event_id TEXT NOT NULL,
                    promotion_id TEXT NOT NULL,
                    agent_id TEXT NOT NULL,
                    previous_version TEXT,
                    active_version TEXT NOT NULL,
                    content_hash TEXT NOT NULL,
                    actor_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (tenant_id, event_id),
                    FOREIGN KEY (tenant_id, promotion_id)
                        REFERENCES agent_candidate_promotions(tenant_id, promotion_id)
                )
            """)
            connection.execute("""
                CREATE INDEX IF NOT EXISTS idx_candidate_promotions_agent
                ON agent_candidate_promotions(tenant_id, agent_id, created_at)
            """)
            connection.execute("""
                CREATE INDEX IF NOT EXISTS idx_candidate_promotion_reviews
                ON agent_candidate_promotion_reviews(tenant_id, promotion_id, created_at)
            """)
            for table in ("agent_candidate_promotion_reviews", "agent_version_activation_events"):
                connection.execute(f"""
                    CREATE TRIGGER IF NOT EXISTS {table}_no_update
                    BEFORE UPDATE ON {table}
                    BEGIN SELECT RAISE(ABORT, '{table} records are append-only'); END
                """)
                connection.execute(f"""
                    CREATE TRIGGER IF NOT EXISTS {table}_no_delete
                    BEFORE DELETE ON {table}
                    BEGIN SELECT RAISE(ABORT, '{table} records are append-only'); END
                """)
            connection.execute("""
                CREATE TRIGGER IF NOT EXISTS agent_candidate_promotions_immutable_identity
                BEFORE UPDATE ON agent_candidate_promotions
                WHEN OLD.tenant_id != NEW.tenant_id
                  OR OLD.promotion_id != NEW.promotion_id
                  OR OLD.comparison_id != NEW.comparison_id
                  OR OLD.agent_id != NEW.agent_id
                  OR OLD.parent_version != NEW.parent_version
                  OR OLD.candidate_version != NEW.candidate_version
                  OR OLD.parent_content_hash != NEW.parent_content_hash
                  OR OLD.candidate_content_hash != NEW.candidate_content_hash
                  OR OLD.requested_by != NEW.requested_by
                  OR OLD.request_hash != NEW.request_hash
                  OR OLD.created_at != NEW.created_at
                BEGIN
                    SELECT RAISE(ABORT, 'promotion identity is immutable');
                END
            """)
            connection.execute("""
                CREATE TRIGGER IF NOT EXISTS agent_candidate_promotions_no_delete
                BEFORE DELETE ON agent_candidate_promotions
                BEGIN SELECT RAISE(ABORT, 'promotion requests are retained'); END
            """)

    @staticmethod
    def _review(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "review_id": row["review_id"], "reviewer_id": row["reviewer_id"],
            "decision": row["decision"], "reason": row["reason"],
            "created_at": row["created_at"],
        }

    @classmethod
    def _record(cls, connection: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
        reviews = connection.execute("""
            SELECT * FROM agent_candidate_promotion_reviews
            WHERE tenant_id=? AND promotion_id=? ORDER BY created_at, review_id
        """, (row["tenant_id"], row["promotion_id"])).fetchall()
        approvals = sum(item["decision"] == "approve" for item in reviews)
        rejections = sum(item["decision"] == "reject" for item in reviews)
        return {
            "promotion_id": row["promotion_id"], "comparison_id": row["comparison_id"],
            "agent_id": row["agent_id"], "parent_version": row["parent_version"],
            "candidate_version": row["candidate_version"],
            "parent_content_hash": row["parent_content_hash"],
            "candidate_content_hash": row["candidate_content_hash"],
            "requested_by": row["requested_by"], "status": row["status"],
            "approval_count": approvals, "rejection_count": rejections,
            "required_independent_approvals": 2, "reviews": [cls._review(x) for x in reviews],
            "created_at": row["created_at"], "activated_at": row["activated_at"],
            "promotion_eligible": row["status"] == "activated",
            "decision_authority": "dual_control_verified_experiment",
        }

    def request(self, comparison_id: str, tenant_id: str, actor_id: str) -> tuple[dict[str, Any], bool]:
        for name, value, maximum in (("comparison_id", comparison_id, 128),
                                     ("tenant_id", tenant_id, 128), ("actor_id", actor_id, 256)):
            if not isinstance(value, str) or not value.strip() or len(value) > maximum:
                raise CandidatePromotionValidationError(f"{name} must contain 1 to {maximum} characters")
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            comparison = connection.execute("""
                SELECT * FROM agent_experiment_comparisons
                WHERE tenant_id=? AND comparison_id=?
            """, (tenant_id, comparison_id)).fetchone()
            if comparison is None:
                raise CandidatePromotionNotFoundError(comparison_id)
            result = json.loads(comparison["comparison_result_json"])
            if not comparison["evidence_verified"]:
                raise CandidatePromotionValidationError("Promotion requires server-verified execution evidence")
            if result.get("execution_evidence_verified") is not True:
                raise CandidatePromotionValidationError("Comparison does not attest execution evidence")
            scores = result.get("score", {})
            passed = result.get("passed", {})
            if (not isinstance(scores, dict) or not isinstance(passed, dict)
                    or passed.get("candidate") is not True
                    or not isinstance(scores.get("candidate"), (int, float))
                    or not isinstance(scores.get("parent"), (int, float))
                    or isinstance(scores.get("candidate"), bool)
                    or scores["candidate"] <= scores["parent"]):
                raise CandidatePromotionValidationError(
                    "Candidate must pass the pinned evaluation and score higher than its parent"
                )
            parent = connection.execute("""
                SELECT content_hash FROM agent_versions
                WHERE tenant_id=? AND agent_id=? AND version=?
            """, (tenant_id, comparison["agent_id"], comparison["parent_version"])).fetchone()
            candidate = connection.execute("""
                SELECT content_hash, parent_artifact_id, manifest_json FROM agent_versions
                WHERE tenant_id=? AND agent_id=? AND version=?
            """, (tenant_id, comparison["agent_id"], comparison["candidate_version"])).fetchone()
            if parent is None or candidate is None:
                raise CandidatePromotionNotFoundError("Parent or candidate version is not available")
            if parent["content_hash"] != comparison["parent_content_hash"] or candidate["content_hash"] != comparison["candidate_content_hash"]:
                raise CandidatePromotionConflictError("Comparison content hashes no longer match immutable versions")
            if candidate["parent_artifact_id"] != f'{comparison["agent_id"]}@{comparison["parent_version"]}':
                raise CandidatePromotionValidationError("Candidate lineage does not match comparison parent")
            manifest = json.loads(candidate["manifest_json"])
            if manifest.get("provenance", {}).get("origin") != "derived":
                raise CandidatePromotionValidationError("Only derived immutable candidates may be promoted")
            existing = connection.execute("""
                SELECT * FROM agent_candidate_promotions
                WHERE tenant_id=? AND comparison_id=?
            """, (tenant_id, comparison_id)).fetchone()
            if existing is not None:
                if existing["requested_by"] != actor_id:
                    raise CandidatePromotionConflictError("Comparison already has a promotion request")
                return self._record(connection, existing), False
            active = connection.execute("""
                SELECT version FROM agent_active_versions WHERE tenant_id=? AND agent_id=?
            """, (tenant_id, comparison["agent_id"])).fetchone()
            if active is not None and active["version"] != comparison["parent_version"]:
                raise CandidatePromotionConflictError("Comparison parent is no longer the active agent version")
            if active is None:
                connection.execute("""
                    INSERT INTO agent_active_versions(tenant_id, agent_id, version, content_hash, updated_at, updated_by)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (tenant_id, comparison["agent_id"], comparison["parent_version"],
                      parent["content_hash"], _now(), actor_id))
            promotion_id = str(uuid.uuid4())
            created_at = _now()
            identity = {
                "comparison_id": comparison_id, "tenant_id": tenant_id, "actor_id": actor_id,
                "parent_hash": parent["content_hash"], "candidate_hash": candidate["content_hash"],
            }
            connection.execute("""
                INSERT INTO agent_candidate_promotions(
                    tenant_id, promotion_id, comparison_id, agent_id, parent_version,
                    candidate_version, parent_content_hash, candidate_content_hash,
                    requested_by, request_hash, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)
            """, (tenant_id, promotion_id, comparison_id, comparison["agent_id"],
                  comparison["parent_version"], comparison["candidate_version"],
                  parent["content_hash"], candidate["content_hash"], actor_id,
                  _digest(identity), created_at))
            row = connection.execute("""
                SELECT * FROM agent_candidate_promotions WHERE tenant_id=? AND promotion_id=?
            """, (tenant_id, promotion_id)).fetchone()
            return self._record(connection, row), True

    def review(self, promotion_id: str, tenant_id: str, reviewer_id: str,
               decision: str, reason: str, idempotency_key: str) -> dict[str, Any]:
        for name, value, maximum in (("promotion_id", promotion_id, 128),
                                     ("tenant_id", tenant_id, 128), ("reviewer_id", reviewer_id, 256),
                                     ("idempotency_key", idempotency_key, 128)):
            if not isinstance(value, str) or not value.strip() or len(value) > maximum:
                raise CandidatePromotionValidationError(f"{name} must contain 1 to {maximum} characters")
        if decision not in {"approve", "reject"}:
            raise CandidatePromotionValidationError("decision must be approve or reject")
        if not isinstance(reason, str) or not 10 <= len(reason.strip()) <= 2000:
            raise CandidatePromotionValidationError("reason must contain 10 to 2000 non-whitespace characters")
        reason = reason.strip()
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            promotion = connection.execute("""
                SELECT * FROM agent_candidate_promotions
                WHERE tenant_id=? AND promotion_id=?
            """, (tenant_id, promotion_id)).fetchone()
            if promotion is None:
                raise CandidatePromotionNotFoundError(promotion_id)
            if promotion["requested_by"] == reviewer_id:
                raise CandidatePromotionValidationError("Promotion requester cannot approve or reject their own request")
            replay = connection.execute("""
                SELECT * FROM agent_candidate_promotion_reviews
                WHERE tenant_id=? AND idempotency_key=?
            """, (tenant_id, idempotency_key)).fetchone()
            request_hash = _digest({"promotion_id": promotion_id, "reviewer_id": reviewer_id,
                                    "decision": decision, "reason": reason})
            if replay is not None:
                if replay["request_hash"] != request_hash:
                    raise CandidatePromotionConflictError("Idempotency-Key was used for a different review")
                return self._record(connection, promotion)
            if promotion["status"] != "pending":
                raise CandidatePromotionConflictError("Promotion request is no longer pending")
            prior = connection.execute("""
                SELECT 1 FROM agent_candidate_promotion_reviews
                WHERE tenant_id=? AND promotion_id=? AND reviewer_id=?
            """, (tenant_id, promotion_id, reviewer_id)).fetchone()
            if prior is not None:
                raise CandidatePromotionConflictError("Reviewer may submit only one immutable decision")
            review_id = str(uuid.uuid4())
            connection.execute("""
                INSERT INTO agent_candidate_promotion_reviews(
                    tenant_id, review_id, promotion_id, reviewer_id, decision,
                    reason, idempotency_key, request_hash, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (tenant_id, review_id, promotion_id, reviewer_id, decision,
                  reason, idempotency_key, request_hash, _now()))
            if decision == "reject":
                connection.execute("""
                    UPDATE agent_candidate_promotions SET status='rejected'
                    WHERE tenant_id=? AND promotion_id=?
                """, (tenant_id, promotion_id))
            else:
                count = connection.execute("""
                    SELECT COUNT(*) FROM agent_candidate_promotion_reviews
                    WHERE tenant_id=? AND promotion_id=? AND decision='approve'
                """, (tenant_id, promotion_id)).fetchone()[0]
                if count >= 2:
                    active = connection.execute("""
                        SELECT version FROM agent_active_versions
                        WHERE tenant_id=? AND agent_id=?
                    """, (tenant_id, promotion["agent_id"])).fetchone()
                    if active is None or active["version"] != promotion["parent_version"]:
                        raise CandidatePromotionConflictError("Active version changed while promotion was reviewed")
                    cursor = connection.execute("""
                        UPDATE agent_active_versions SET version=?, content_hash=?, updated_at=?, updated_by=?
                        WHERE tenant_id=? AND agent_id=? AND version=?
                    """, (promotion["candidate_version"], promotion["candidate_content_hash"],
                          _now(), reviewer_id, tenant_id, promotion["agent_id"], promotion["parent_version"]))
                    if cursor.rowcount != 1:
                        raise CandidatePromotionConflictError("Active-version compare-and-swap failed")
                    connection.execute("""
                        UPDATE agent_candidate_promotions SET status='activated', activated_at=?
                        WHERE tenant_id=? AND promotion_id=? AND status='pending'
                    """, (_now(), tenant_id, promotion_id))
                    connection.execute("""
                        INSERT INTO agent_version_activation_events(
                            tenant_id, event_id, promotion_id, agent_id, previous_version,
                            active_version, content_hash, actor_id, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (tenant_id, str(uuid.uuid4()), promotion_id, promotion["agent_id"],
                          promotion["parent_version"], promotion["candidate_version"],
                          promotion["candidate_content_hash"], reviewer_id, _now()))
            updated = connection.execute("""
                SELECT * FROM agent_candidate_promotions WHERE tenant_id=? AND promotion_id=?
            """, (tenant_id, promotion_id)).fetchone()
            return self._record(connection, updated)

    def get(self, promotion_id: str, tenant_id: str) -> dict[str, Any]:
        with self._connection() as connection:
            row = connection.execute("""
                SELECT * FROM agent_candidate_promotions WHERE tenant_id=? AND promotion_id=?
            """, (tenant_id, promotion_id)).fetchone()
            if row is None:
                raise CandidatePromotionNotFoundError(promotion_id)
            return self._record(connection, row)


    def resolve_active(self, agent_id: str, tenant_id: str) -> dict[str, Any]:
        """Resolve the active immutable version and verify its registry content hash."""
        for name, value, maximum in (("agent_id", agent_id, 128), ("tenant_id", tenant_id, 128)):
            if not isinstance(value, str) or not value.strip() or len(value) > maximum:
                raise CandidatePromotionValidationError(f"{name} must contain 1 to {maximum} characters")
        with self._connection() as connection:
            row = connection.execute("""
                SELECT av.version AS active_version, av.content_hash AS active_hash,
                       av.updated_at, av.updated_by, v.content_hash AS registry_hash,
                       v.manifest_json
                FROM agent_active_versions av
                JOIN agent_versions v
                  ON v.tenant_id=av.tenant_id AND v.agent_id=av.agent_id AND v.version=av.version
                WHERE av.tenant_id=? AND av.agent_id=?
            """, (tenant_id, agent_id)).fetchone()
            if row is None:
                raise CandidatePromotionNotFoundError(agent_id)
            try:
                manifest = json.loads(row["manifest_json"])
            except (TypeError, json.JSONDecodeError) as exc:
                raise CandidatePromotionConflictError("Active immutable manifest is unreadable") from exc
            calculated_hash = _digest(manifest)
            if (row["active_hash"] != row["registry_hash"]
                    or calculated_hash != row["registry_hash"]):
                raise CandidatePromotionConflictError("Active-version pointer does not match immutable registry content")
            if manifest.get("agent_id") != agent_id or manifest.get("version") != row["active_version"]:
                raise CandidatePromotionConflictError("Active manifest identity does not match its registry key")
            return {
                "agent_id": agent_id, "version": row["active_version"],
                "content_hash": row["registry_hash"], "manifest": manifest,
                "updated_at": row["updated_at"], "updated_by": row["updated_by"],
                "tenant_id": tenant_id,
            }

    def active(self, agent_id: str, tenant_id: str) -> dict[str, Any]:
        with self._connection() as connection:
            row = connection.execute("""
                SELECT version, content_hash, updated_at, updated_by FROM agent_active_versions
                WHERE tenant_id=? AND agent_id=?
            """, (tenant_id, agent_id)).fetchone()
            if row is None:
                raise CandidatePromotionNotFoundError(agent_id)
            return {"agent_id": agent_id, "version": row["version"],
                    "content_hash": row["content_hash"], "updated_at": row["updated_at"],
                    "updated_by": row["updated_by"]}
