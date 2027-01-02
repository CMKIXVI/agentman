"""Tenant-scoped immutable workflow artifact registry."""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .workflow_contract import validate_workflow

_ID = re.compile(r"^[a-z0-9][a-z0-9._-]{2,127}$")
_VERSION = re.compile(r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$")

class WorkflowArtifactError(Exception): pass
class WorkflowArtifactValidationError(WorkflowArtifactError): pass
class WorkflowArtifactConflictError(WorkflowArtifactError): pass
class WorkflowArtifactNotFoundError(WorkflowArtifactError): pass

@dataclass(frozen=True)
class WorkflowArtifact:
    tenant_id: str
    workflow_id: str
    version: str
    content_hash: str
    definition: dict[str, Any]
    dependency_pins: list[dict[str, str]]
    created_by: str
    created_at: str

class WorkflowArtifactRegistry:
    """Persist immutable graphs and pin each referenced active capability version."""
    def __init__(self, database_path: str | Path, capability_lifecycle: Any):
        self.database_path = str(database_path)
        self.capability_lifecycle = capability_lifecycle
        self._closed = False
        self._memory = self.database_path == ":memory:"
        self._dsn = f"file:agentman-workflows-{id(self)}?mode=memory&cache=shared" if self._memory else self.database_path
        self._keeper = sqlite3.connect(self._dsn, uri=True, timeout=10) if self._memory else None
        if not self._memory: Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def close(self):
        if self._closed: return
        self._closed = True
        if self._keeper is not None:
            self._keeper.close()
            self._keeper = None

    def _connect(self):
        if self._closed: raise RuntimeError("workflow artifact registry is closed")
        db = sqlite3.connect(self._dsn, uri=self._memory, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=10000")
        return db

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        db = self._connect()
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def _initialize(self):
        with self._connection() as db:
            if not self._memory: db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS workflow_artifacts (
                    tenant_id TEXT NOT NULL, workflow_id TEXT NOT NULL, version TEXT NOT NULL,
                    content_hash TEXT NOT NULL, definition_json TEXT NOT NULL,
                    dependency_pins_json TEXT NOT NULL, created_by TEXT NOT NULL,
                    created_at TEXT NOT NULL, PRIMARY KEY(tenant_id,workflow_id,version),
                    FOREIGN KEY(tenant_id) REFERENCES tenants(tenant_id)
                );
                CREATE INDEX IF NOT EXISTS idx_workflow_artifacts_tenant
                    ON workflow_artifacts(tenant_id,workflow_id,created_at DESC);
                CREATE TRIGGER IF NOT EXISTS workflow_artifacts_no_update
                    BEFORE UPDATE ON workflow_artifacts
                    BEGIN SELECT RAISE(ABORT,'workflow artifacts are immutable'); END;
                CREATE TRIGGER IF NOT EXISTS workflow_artifacts_no_delete
                    BEFORE DELETE ON workflow_artifacts
                    BEGIN SELECT RAISE(ABORT,'workflow artifacts are immutable'); END;
            """)

    @staticmethod
    def _canonical(value):
        return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)

    @staticmethod
    def _record(row):
        return WorkflowArtifact(
            tenant_id=row["tenant_id"], workflow_id=row["workflow_id"], version=row["version"],
            content_hash=row["content_hash"], definition=json.loads(row["definition_json"]),
            dependency_pins=json.loads(row["dependency_pins_json"]),
            created_by=row["created_by"], created_at=row["created_at"],
        )

    def register(self, definition, tenant_id, actor_id):
        if not isinstance(tenant_id,str) or not tenant_id.strip() or len(tenant_id)>128:
            raise WorkflowArtifactValidationError("A valid tenant identity is required")
        if not isinstance(actor_id,str) or not actor_id.strip() or len(actor_id)>128:
            raise WorkflowArtifactValidationError("A valid actor identity is required")
        if not isinstance(definition,dict):
            raise WorkflowArtifactValidationError("Workflow definition must be an object")
        errors = validate_workflow(definition)
        if errors: raise WorkflowArtifactValidationError(json.dumps(errors,sort_keys=True))
        workflow_id, version = definition["workflow_id"], definition["version"]
        if not _ID.fullmatch(workflow_id) or not _VERSION.fullmatch(version):
            raise WorkflowArtifactValidationError("Workflow ID or semantic version is invalid")
        pins, seen = [], set()
        for node in definition["nodes"]:
            if node["type"] != "tool": continue
            ref = node["capability_ref"]
            if "@" not in ref:
                raise WorkflowArtifactValidationError(f"Tool node {node['node_id']} must pin capability_ref as capability_id@version")
            capability_id, capability_version = ref.rsplit("@",1)
            key = (capability_id,capability_version)
            if key in seen: continue
            seen.add(key)
            try:
                resolved = self.capability_lifecycle.resolve(tenant_id,capability_id,capability_version)
            except Exception as exc:
                raise WorkflowArtifactValidationError(f"Tool node {node['node_id']} references a capability that is not active") from exc
            pins.append({"capability_id":capability_id,"version":capability_version,"content_hash":resolved["content_hash"]})
        serialized = self._canonical(definition)
        pins_json = self._canonical(pins)
        digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
        with self._connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM workflow_artifacts WHERE tenant_id=? AND workflow_id=? AND version=?",(tenant_id,workflow_id,version)).fetchone()
            if row is not None:
                record = self._record(row)
                if record.content_hash != digest or record.dependency_pins != pins:
                    raise WorkflowArtifactConflictError(f"{workflow_id}@{version} is immutable and already exists")
                return record, False
            created_at = datetime.now(UTC).isoformat()
            db.execute("INSERT INTO workflow_artifacts VALUES(?,?,?,?,?,?,?,?)",
                (tenant_id,workflow_id,version,digest,serialized,pins_json,actor_id,created_at))
            row = db.execute("SELECT * FROM workflow_artifacts WHERE tenant_id=? AND workflow_id=? AND version=?",(tenant_id,workflow_id,version)).fetchone()
        return self._record(row), True

    def get(self,tenant_id,workflow_id,version):
        with self._connection() as db:
            row = db.execute("SELECT * FROM workflow_artifacts WHERE tenant_id=? AND workflow_id=? AND version=?",(tenant_id,workflow_id,version)).fetchone()
        if row is None: raise WorkflowArtifactNotFoundError("Workflow version not found")
        return self._record(row)

    def list(self,tenant_id,limit=50,offset=0):
        if not isinstance(limit,int) or not 1<=limit<=100: raise WorkflowArtifactValidationError("limit must be between 1 and 100")
        if not isinstance(offset,int) or offset<0: raise WorkflowArtifactValidationError("offset must be non-negative")
        with self._connection() as db:
            rows = db.execute("SELECT * FROM workflow_artifacts WHERE tenant_id=? ORDER BY workflow_id ASC,created_at DESC,version DESC LIMIT ? OFFSET ?",(tenant_id,limit,offset)).fetchall()
        return [self._record(row) for row in rows]
