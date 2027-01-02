"""Durable execution for immutable AgentMan workflow graphs.

Workflow graphs are declarative. Only explicitly registered server-side actions execute;
tenant, company and principal scope always come from the authenticated API boundary.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from .registry import canonical_json


class WorkflowRunError(Exception): pass
class WorkflowRunConflict(WorkflowRunError): pass
class WorkflowRunNotFound(WorkflowRunError): pass
class WorkflowRunActionUnavailable(WorkflowRunError): pass


def _validate_run_identity(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value or len(value) > 256:
        raise ValueError(f"{label} must contain 1 to 256 characters")
    if value != value.strip():
        raise ValueError(f"{label} must not have leading or trailing whitespace")
    if any(ord(character) < 32 or 127 <= ord(character) <= 159 for character in value):
        raise ValueError(f"{label} must not contain control characters")
    return value


def _validate_idempotency_key(value: Any) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", value):
        raise ValueError("idempotency key must be 1 to 128 safe ASCII characters")
    return value


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _resolve(value: Any, outputs: dict[str, Any], allowed: set[str]) -> Any:
    if isinstance(value, dict):
        if "$from" in value:
            spec = value["$from"]
            if len(value) != 1 or not isinstance(spec, dict) or set(spec) != {"step", "path"}:
                raise ValueError("$from must contain exactly step and path")
            step, path = spec["step"], spec["path"]
            if not isinstance(step, str) or not isinstance(path, str) or step not in allowed:
                raise ValueError("output reference must name an explicit incoming dependency")
            current = outputs.get(step)
            for segment in path.split("."):
                if not segment:
                    raise ValueError("output path has an empty segment")
                if isinstance(current, dict) and segment in current:
                    current = current[segment]
                elif isinstance(current, list) and segment.isdigit() and int(segment) < len(current):
                    current = current[int(segment)]
                else:
                    raise ValueError(f"output path does not exist: {path}")
            return json.loads(canonical_json(current))
        return {key: _resolve(item, outputs, allowed) for key, item in value.items()}
    if isinstance(value, list):
        return [_resolve(item, outputs, allowed) for item in value]
    return value


class _ClosingConnection(sqlite3.Connection):
    def __exit__(self, exc_type, exc_value, traceback):
        try:
            return super().__exit__(exc_type, exc_value, traceback)
        finally:
            self.close()


class DurableWorkflowRuntime:
    """SQLite-backed workflow runs, node checkpoints and append-only event history."""

    def __init__(self, database_path: str | Path):
        self.path = str(database_path)
        self.actions: dict[str, Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]] = {}
        self.closed = False
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.uri = self.path == ":memory:"
        self.dsn = f"file:workflow-runtime-{id(self)}?mode=memory&cache=shared" if self.uri else self.path
        self.keeper = sqlite3.connect(self.dsn, uri=True) if self.uri else None
        self._init()

    def close(self):
        if self.closed: return
        self.closed = True
        if self.keeper: self.keeper.close()

    def _db(self):
        if self.closed: raise RuntimeError("workflow runtime is closed")
        db = sqlite3.connect(self.dsn, uri=self.uri, timeout=10, factory=_ClosingConnection)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=10000")
        return db

    def _init(self):
        with self._db() as db:
            if not self.uri: db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
            CREATE TABLE IF NOT EXISTS workflow_runs(
              run_id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, company_id TEXT NOT NULL,
              subject_id TEXT NOT NULL, workflow_id TEXT NOT NULL, workflow_version TEXT NOT NULL,
              workflow_hash TEXT NOT NULL, idempotency_hash TEXT NOT NULL, request_hash TEXT NOT NULL,
              status TEXT NOT NULL, input_json TEXT NOT NULL, outputs_json TEXT NOT NULL,
              created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
              UNIQUE(tenant_id,company_id,idempotency_hash));
            CREATE INDEX IF NOT EXISTS idx_workflow_runs_tenant_company
              ON workflow_runs(tenant_id,company_id,created_at DESC);
            CREATE TABLE IF NOT EXISTS workflow_run_nodes(
              run_id TEXT NOT NULL REFERENCES workflow_runs(run_id), tenant_id TEXT NOT NULL,
              company_id TEXT NOT NULL, node_id TEXT NOT NULL, node_type TEXT NOT NULL,
              status TEXT NOT NULL, input_json TEXT NOT NULL, output_json TEXT,
              error_code TEXT, started_at TEXT, finished_at TEXT,
              PRIMARY KEY(run_id,node_id));
            CREATE TABLE IF NOT EXISTS workflow_run_events(
              event_id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES workflow_runs(run_id),
              tenant_id TEXT NOT NULL, company_id TEXT NOT NULL, actor_id TEXT NOT NULL,
              node_id TEXT, event_type TEXT NOT NULL, payload_json TEXT NOT NULL,
              created_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS workflow_resume_leases(
              run_id TEXT PRIMARY KEY REFERENCES workflow_runs(run_id),
              tenant_id TEXT NOT NULL, company_id TEXT NOT NULL,
              lease_token TEXT NOT NULL, expires_at TEXT NOT NULL,
              attempt INTEGER NOT NULL DEFAULT 1, updated_at TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS idx_workflow_resume_lease_expiry
              ON workflow_resume_leases(expires_at);
            CREATE INDEX IF NOT EXISTS idx_workflow_events_scope
              ON workflow_run_events(tenant_id,company_id,run_id,created_at);
            CREATE TRIGGER IF NOT EXISTS workflow_run_events_no_update
              BEFORE UPDATE ON workflow_run_events BEGIN SELECT RAISE(ABORT,'events are append-only'); END;
            CREATE TRIGGER IF NOT EXISTS workflow_run_events_no_delete
              BEFORE DELETE ON workflow_run_events BEGIN SELECT RAISE(ABORT,'events are append-only'); END;
            """)

    def register_action(self, name: str, handler: Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]):
        if not name or not callable(handler): raise ValueError("trusted action name and handler required")
        if name in self.actions: raise ValueError(f"action already registered: {name}")
        self.actions[name] = handler

    def _event(self, db, run, actor, event, node=None, payload=None):
        db.execute("INSERT INTO workflow_run_events VALUES(?,?,?,?,?,?,?,?,?)",
          (str(uuid.uuid4()),run["run_id"],run["tenant_id"],run["company_id"],actor,node,event,
           canonical_json(payload or {}),_now()))

    def execute(self, artifact, tenant_id: str, company_id: str, subject_id: str,
                idempotency_key: str, trigger_input: dict[str, Any], context: dict[str, Any]):
        tenant_id = _validate_run_identity(tenant_id, "tenant_id")
        company_id = _validate_run_identity(company_id, "company_id")
        subject_id = _validate_run_identity(subject_id, "subject_id")
        idempotency_key = _validate_idempotency_key(idempotency_key)
        if len(canonical_json(trigger_input).encode()) > 262144:
            raise ValueError("oversized workflow input")
        definition = artifact.definition
        nodes = {n["node_id"]: n for n in definition["nodes"]}
        ordered = self._ordered_nodes(definition)
        unsupported = [n["node_id"] for n in nodes.values() if n["type"] not in {"trigger", "tool"}]
        if unsupported:
            raise WorkflowRunActionUnavailable("runtime currently admits trigger/tool nodes only; unsupported nodes: " + ",".join(unsupported))
        for node in nodes.values():
            if node["type"] == "tool" and "capability:" + node["capability_ref"] not in self.actions:
                raise WorkflowRunActionUnavailable(node["capability_ref"])
        keyhash = hashlib.sha256(idempotency_key.encode()).hexdigest()
        request_hash = hashlib.sha256(canonical_json({"workflow_hash": artifact.content_hash, "input": trigger_input, "subject_id": subject_id}).encode()).hexdigest()
        now = _now()
        run = {"run_id": str(uuid.uuid4()), "tenant_id": tenant_id, "company_id": company_id,
               "subject_id": subject_id, "workflow_id": artifact.workflow_id, "workflow_version": artifact.version,
               "workflow_hash": artifact.content_hash, "status": "running"}
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute("SELECT * FROM workflow_runs WHERE tenant_id=? AND company_id=? AND idempotency_hash=?",
                             (tenant_id, company_id, keyhash)).fetchone()
            if old:
                if old["request_hash"] != request_hash:
                    raise WorkflowRunConflict("idempotency key reused with different input or principal")
                return self.get(old["run_id"], tenant_id, company_id), False
            db.execute("INSERT INTO workflow_runs VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (run["run_id"], tenant_id, company_id, subject_id, artifact.workflow_id, artifact.version,
                 artifact.content_hash, keyhash, request_hash, "running", canonical_json(trigger_input), "{}", now, now))
            self._event(db, run, subject_id, "run.started", payload={"workflow_id": artifact.workflow_id, "version": artifact.version})
            for node in nodes.values():
                db.execute("INSERT INTO workflow_run_nodes VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    (run["run_id"], tenant_id, company_id, node["node_id"], node["type"], "queued", "{}", None, None, None, None))
        outputs: dict[str, Any] = {}
        completed: set[str] = set()
        node_id = definition["entry_node_id"]
        try:
            for node_id in ordered: