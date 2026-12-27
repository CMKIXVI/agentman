"""Governed, exact-version capability admission for immutable agent artifacts."""
from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from collections.abc import Iterator
from typing import Any

from .capability_registry import CapabilityNotFoundError


class AdmissionError(ValueError):
    pass


class AdmissionConflict(AdmissionError):
    pass


class AdmissionNotFound(AdmissionError):
    pass


def _require_identity(value: Any, label: str) -> str:
    """Validate an external identity before it reaches SQL or registry lookups."""
    if not isinstance(value, str) or not value.strip() or len(value) > 256:
        raise AdmissionError(f"{label} identity must contain 1 to 256 characters")
    return value


def _require_reason(value: Any) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 512:
        raise AdmissionError("revocation reason must contain 1 to 512 characters")
    return value.strip()

def _require_page(limit: Any, offset: Any) -> tuple[int, int]:
    """Validate bounded SQL pagination without accepting bool-as-int values."""
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 200:
        raise AdmissionError("page limit must be an integer from 1 to 200")
    if isinstance(offset, bool) or not isinstance(offset, int) or not 0 <= offset <= 100_000:
        raise AdmissionError("page offset must be an integer from 0 to 100000")
    return limit, offset


class AgentCapabilityAdmission:
    """Two-person admission ledger; it never mutates an immutable agent manifest."""

    def __init__(self, database_path: str | Path, agents: Any, capabilities: Any,
                 lifecycle: Any, trusted_bindings: dict[tuple[str, str], tuple[str, str, str]]):
        self.database_path = str(database_path)
        self.agents = agents
        self.capabilities = capabilities
        self.lifecycle = lifecycle
        self.trusted_bindings = dict(trusted_bindings)
        self._initialize()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.database_path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=10000")
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def _now() -> str:
        return datetime.now(UTC).isoformat()

    def _initialize(self) -> None:
        Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS agent_capability_admissions (
                    admission_id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    agent_id TEXT NOT NULL,
                    agent_version TEXT NOT NULL,
                    agent_hash TEXT NOT NULL,
                    capability_id TEXT NOT NULL,
                    capability_version TEXT NOT NULL,
                    capability_hash TEXT NOT NULL,
                    workload_kind TEXT NOT NULL,
                    handler_id TEXT NOT NULL,
                    handler_version TEXT NOT NULL,
                    requested_by TEXT NOT NULL,
                    approved_by TEXT,
                    status TEXT NOT NULL CHECK(status IN ('pending','approved','revoked')),
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(tenant_id,agent_id,agent_version,capability_id,capability_version)
                );
                CREATE INDEX IF NOT EXISTS idx_agent_capability_admissions_scope
                  ON agent_capability_admissions(tenant_id,agent_id,agent_version,status);
                CREATE TABLE IF NOT EXISTS agent_capability_admission_events (
                    event_id TEXT PRIMARY KEY,
                    admission_id TEXT NOT NULL REFERENCES agent_capability_admissions(admission_id),
                    tenant_id TEXT NOT NULL,
                    actor_id TEXT NOT NULL,
                    event_type TEXT NOT NULL CHECK(event_type IN ('requested','approved','revoked')),
                    detail_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_agent_capability_admission_events
                  ON agent_capability_admission_events(tenant_id,admission_id,created_at);
                -- Match the event page's tenant/admission/time/id ordering in one index.
                CREATE INDEX IF NOT EXISTS idx_agent_capability_admission_events_page
                  ON agent_capability_admission_events(
                    tenant_id,admission_id,created_at,event_id
                  );
                CREATE TRIGGER IF NOT EXISTS agent_capability_admission_events_no_update
                  BEFORE UPDATE ON agent_capability_admission_events
                  BEGIN SELECT RAISE(ABORT,'admission events are append-only'); END;
                CREATE TRIGGER IF NOT EXISTS agent_capability_admission_events_no_delete
                  BEFORE DELETE ON agent_capability_admission_events
                  BEGIN SELECT RAISE(ABORT,'admission events are append-only'); END;
            """)

    @staticmethod
    def _record(row: sqlite3.Row) -> dict[str, Any]:
        return {key: row[key] for key in row}

    def _pinned_inputs(self, tenant_id: str, agent_id: str, agent_version: str,
                       capability_id: str, capability_version: str) -> tuple[Any, Any, tuple[str,str,str]]:
        agent = self.agents.get(agent_id, agent_version, tenant_id)
        capability = self.capabilities.get(capability_id, capability_version, tenant_id)
        tags = agent.manifest.get("tags", [])
        if "capability:" + capability_id not in tags:
            raise AdmissionError("capability is not a declared requirement of this agent version")
        self.lifecycle.resolve(tenant_id, capability_id, capability_version)
        binding = self.trusted_bindings.get((capability_id, capability_version))
        if binding is None:
            raise AdmissionError("no trusted server binding exists for this exact capability version")
        if not all(isinstance(part, str) and part.strip() for part in binding):
            raise AdmissionError("trusted handler binding is malformed")
        return agent, capability, binding

    def propose(self, tenant_id: str, agent_id: str, agent_version: str,
                capability_id: str, capability_version: str, actor_id: str) -> tuple[dict[str, Any], bool]:
        for value, label in ((tenant_id, "tenant"), (agent_id, "agent"),
                             (agent_version, "agent version"), (capability_id, "capability"),
                             (capability_version, "capability version"), (actor_id, "actor")):
            _require_identity(value, label)
        agent, capability, binding = self._pinned_inputs(
            tenant_id, agent_id, agent_version, capability_id, capability_version)
        now = self._now()
        admission_id = str(uuid.uuid4())
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute("""SELECT * FROM agent_capability_admissions
                WHERE tenant_id=? AND agent_id=? AND agent_version=?
                  AND capability_id=? AND capability_version=?""",
                (tenant_id, agent_id, agent_version, capability_id, capability_version)).fetchone()
            if old:
                if old["agent_hash"] != agent.content_hash or old["capability_hash"] != capability.content_hash:
                    raise AdmissionConflict("immutable artifact hash changed for an existing admission")
                return self._record(old), False
            db.execute("""INSERT INTO agent_capability_admissions VALUES
                (?,?,?,?,?,?,?,?,?,?,?,?,?,'pending',?,?)""",
                (admission_id, tenant_id, agent_id, agent_version, agent.content_hash,
                 capability_id, capability_version, capability.content_hash,
                 binding[0], binding[1], binding[2], actor_id, None, now, now))
            db.execute("""INSERT INTO agent_capability_admission_events
                VALUES(?,?,?,?,?,?,?)""",
                (str(uuid.uuid4()), admission_id, tenant_id, actor_id, "requested",
                 json.dumps({"agent_hash": agent.content_hash, "capability_hash": capability.content_hash},
                            sort_keys=True), now))
            row = db.execute("SELECT * FROM agent_capability_admissions WHERE admission_id=?",
                             (admission_id,)).fetchone()
        return self._record(row), True

    def approve(self, admission_id: str, tenant_id: str, actor_id: str) -> dict[str, Any]:
        _require_identity(admission_id, "admission")
        _require_identity(tenant_id, "tenant")
        _require_identity(actor_id, "approver")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("""SELECT * FROM agent_capability_admissions
                WHERE admission_id=? AND tenant_id=?""", (admission_id, tenant_id)).fetchone()
            if row is None:
                raise AdmissionNotFound("admission was not found")
            if row["status"] == "approved":
                return self._record(row)
            if row["status"] != "pending":
                raise AdmissionConflict("only pending admissions can be approved")
            if actor_id == row["requested_by"]:
                raise AdmissionConflict("requester cannot approve their own capability admission")
            agent, capability, binding = self._pinned_inputs(
                tenant_id, row["agent_id"], row["agent_version"],
                row["capability_id"], row["capability_version"])
            if agent.content_hash != row["agent_hash"] or capability.content_hash != row["capability_hash"]:
                raise AdmissionConflict("pinned artifact content hash no longer matches")
            if binding != (row["workload_kind"], row["handler_id"], row["handler_version"]):
                raise AdmissionConflict("trusted handler binding changed after proposal")
            now = self._now()
            db.execute("""UPDATE agent_capability_admissions SET status='approved',
                approved_by=?,updated_at=? WHERE admission_id=? AND tenant_id=? AND status='pending'""",
                (actor_id, now, admission_id, tenant_id))
            db.execute("""INSERT INTO agent_capability_admission_events
                VALUES(?,?,?,?,?,?,?)""",
                (str(uuid.uuid4()), admission_id, tenant_id, actor_id, "approved",
                 json.dumps({"agent_hash": row["agent_hash"], "capability_hash": row["capability_hash"]},
                            sort_keys=True), now))
            updated = db.execute("SELECT * FROM agent_capability_admissions WHERE admission_id=?",
                                 (admission_id,)).fetchone()
        return self._record(updated)

    def revoke(self, admission_id: str, tenant_id: str, actor_id: str, reason: str) -> dict[str, Any]:
        _require_identity(admission_id, "admission")
        _require_identity(tenant_id, "tenant")
        _require_identity(actor_id, "actor")
        reason = _require_reason(reason)
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM agent_capability_admissions WHERE admission_id=? AND tenant_id=?",
                             (admission_id, tenant_id)).fetchone()
            if row is None:
                raise AdmissionNotFound("admission was not found")
            if row["status"] == "revoked":
                return self._record(row)
            now = self._now()
            db.execute("""UPDATE agent_capability_admissions SET status='revoked',updated_at=?
                WHERE admission_id=? AND tenant_id=? AND status!='revoked'""",
                       (now, admission_id, tenant_id))
            db.execute("INSERT INTO agent_capability_admission_events VALUES(?,?,?,?,?,?,?)",
                       (str(uuid.uuid4()), admission_id, tenant_id, actor_id, "revoked",
                        json.dumps({"reason": reason}, sort_keys=True), now))
            updated = db.execute("SELECT * FROM agent_capability_admissions WHERE admission_id=?",
                                 (admission_id,)).fetchone()
        return self._record(updated)

    def resolve_for_execution(self, tenant_id: str, agent_id: str, agent_version: str) -> list[dict[str, Any]]:
        _require_identity(tenant_id, "tenant")
        _require_identity(agent_id, "agent")
        _require_identity(agent_version, "agent version")
        self.agents.get(agent_id, agent_version, tenant_id)
        with self._connect() as db:
            rows = db.execute("""SELECT * FROM agent_capability_admissions
                WHERE tenant_id=? AND agent_id=? AND agent_version=? AND status='approved'
                ORDER BY capability_id,capability_version""",
                (tenant_id, agent_id, agent_version)).fetchall()
        resolved = []
        for row in rows:
            current_agent, capability, binding = self._pinned_inputs(
                tenant_id, agent_id, agent_version, row["capability_id"], row["capability_version"])
            if current_agent.content_hash != row["agent_hash"] or capability.content_hash != row["capability_hash"]:
                continue
            if binding != (row["workload_kind"], row["handler_id"], row["handler_version"]):
                continue
            resolved.append({
                "admission_id": row["admission_id"], "capability_id": row["capability_id"],
                "capability_version": row["capability_version"], "capability_hash": row["capability_hash"],
                "workload_kind": binding[0], "handler_id": binding[1], "handler_version": binding[2],
            })
        return resolved


    def resolve_one_for_execution(self, tenant_id: str, agent_id: str, agent_version: str,
                                  capability_id: str, capability_version: str) -> dict[str, Any]:
        """Resolve one approved admission and re-check every immutable execution pin."""
        for value, label in ((tenant_id, "tenant"), (agent_id, "agent"),
                             (agent_version, "agent version"), (capability_id, "capability"),
                             (capability_version, "capability version")):
            _require_identity(value, label)
        with self._connect() as db:
            row = db.execute("""SELECT * FROM agent_capability_admissions
                WHERE tenant_id=? AND agent_id=? AND agent_version=?
                  AND capability_id=? AND capability_version=?""",
                (tenant_id, agent_id, agent_version, capability_id, capability_version)).fetchone()
        if row is None or row["status"] != "approved":
            raise AdmissionNotFound("approved capability admission was not found")
        try:
            agent, capability, binding = self._pinned_inputs(
                tenant_id, agent_id, agent_version, capability_id, capability_version)
        except (AdmissionError, CapabilityNotFoundError) as exc:
            raise AdmissionConflict("approved capability is no longer active and executable") from exc
        if agent.content_hash != row["agent_hash"] or capability.content_hash != row["capability_hash"]:
            raise AdmissionConflict("approved immutable artifact hash no longer matches")
        if binding != (row["workload_kind"], row["handler_id"], row["handler_version"]):
            raise AdmissionConflict("approved trusted handler binding has changed")
        return {
            "admission_id": row["admission_id"], "agent_id": agent_id,
            "agent_version": agent_version, "agent_hash": agent.content_hash,
            "capability_id": capability_id, "capability_version": capability_version,
            "capability_hash": capability.content_hash, "workload_kind": binding[0],
            "handler_id": binding[1], "handler_version": binding[2],
        }

    def list(self, tenant_id: str, agent_id: str, agent_version: str) -> list[dict[str, Any]]:
        _require_identity(tenant_id, "tenant")
        _require_identity(agent_id, "agent")
        _require_identity(agent_version, "agent version")
        with self._connect() as db:
            rows = db.execute("""SELECT * FROM agent_capability_admissions
                WHERE tenant_id=? AND agent_id=? AND agent_version=?
                ORDER BY capability_id,capability_version""",
                (tenant_id, agent_id, agent_version)).fetchall()
        return [self._record(row) for row in rows]

    def list_page(self, tenant_id: str, agent_id: str, agent_version: str,
                  limit: int = 100, offset: int = 0) -> list[dict[str, Any]]:
        """Return a bounded tenant-scoped page without changing the legacy list API."""
        limit, offset = _require_page(limit, offset)
        _require_identity(tenant_id, "tenant")
        _require_identity(agent_id, "agent")
        _require_identity(agent_version, "agent version")
        with self._connect() as db:
            rows = db.execute("""SELECT * FROM agent_capability_admissions
                WHERE tenant_id=? AND agent_id=? AND agent_version=?
                ORDER BY capability_id,capability_version LIMIT ? OFFSET ?""",
                (tenant_id, agent_id, agent_version, limit, offset)).fetchall()
        return [self._record(row) for row in rows]

    def events(self, admission_id: str, tenant_id: str) -> list[dict[str, Any]]:
        _require_identity(admission_id, "admission")
        _require_identity(tenant_id, "tenant")
        with self._connect() as db:
            rows = db.execute("""SELECT * FROM agent_capability_admission_events
                WHERE admission_id=? AND tenant_id=? ORDER BY created_at,event_id""",
                (admission_id, tenant_id)).fetchall()
        if not rows:
            with self._connect() as db:
                exists = db.execute("""SELECT 1 FROM agent_capability_admissions
                    WHERE admission_id=? AND tenant_id=?""", (admission_id, tenant_id)).fetchone()
            if not exists:
                raise AdmissionNotFound("admission was not found")
        return [{**dict(row), "detail": json.loads(row["detail_json"])} for row in rows]
    def events_page(self, admission_id: str, tenant_id: str,
                    limit: int = 100, offset: int = 0) -> list[dict[str, Any]]:
        """Return a bounded, append-only event page for one tenant admission."""
        limit, offset = _require_page(limit, offset)
        _require_identity(admission_id, "admission")
        _require_identity(tenant_id, "tenant")
        with self._connect() as db:
            exists = db.execute("""SELECT 1 FROM agent_capability_admissions
                WHERE admission_id=? AND tenant_id=?""", (admission_id, tenant_id)).fetchone()
            if not exists:
                raise AdmissionNotFound("admission was not found")
            rows = db.execute("""SELECT * FROM agent_capability_admission_events
                WHERE admission_id=? AND tenant_id=?
                ORDER BY created_at,event_id LIMIT ? OFFSET ?""",
                (admission_id, tenant_id, limit, offset)).fetchall()
        return [{**dict(row), "detail": json.loads(row["detail_json"])} for row in rows]
