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
        """Register a trusted handler under a pinned capability version key.

        The key is internal and must match the same ``capability:<id>@<version>``
        reference stored in immutable workflow artifacts. Model-provided module
        paths or unversioned aliases are never accepted here.
        """
        if not isinstance(name, str):
            raise TypeError("trusted action name must be a string")
        if not callable(handler):
            raise TypeError("trusted action handler must be callable")
        match = re.fullmatch(
            r"capability:[a-z0-9][a-z0-9._-]{2,127}@"
            r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
            r"(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?",
            name,
        )
        if match is None:
            raise ValueError("trusted action name must be a pinned capability:<id>@<version> reference")
        if name in self.actions:
            raise ValueError(f"action already registered: {name}")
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
                node = nodes[node_id]
                allowed = {edge["source_node_id"] for edge in definition["edges"]
                           if edge["target_node_id"] == node_id and edge["kind"] != "loop_back"}
                if any(source not in completed for source in allowed):
                    raise ValueError("workflow predecessor has not completed")
                node_input = trigger_input if node["type"] == "trigger" else _resolve(node.get("input", {}), outputs, allowed)
                if node["type"] == "trigger":
                    output = {"accepted": True, "input": trigger_input}
                else:
                    output = self.actions["capability:" + node["capability_ref"]](node_input,
                        {**context, "tenant_id": tenant_id, "company_id": company_id, "subject_id": subject_id,
                         "run_id": run["run_id"], "node_id": node_id, "workflow_id": artifact.workflow_id,
                         "workflow_version": artifact.version})
                    if not isinstance(output, dict):
                        raise TypeError("workflow action must return an object")
                if self._is_pending_job(output):
                    if len(canonical_json(output).encode()) > 4096:
                        raise ValueError("pending job reference exceeds its size limit")
                    run["status"] = "waiting"
                    with self._db() as db:
                        db.execute("BEGIN IMMEDIATE")
                        db.execute("UPDATE workflow_run_nodes SET status='waiting',input_json=?,output_json=?,started_at=? WHERE run_id=? AND node_id=? AND tenant_id=? AND company_id=?",
                            (canonical_json(node_input), canonical_json(output), _now(), run["run_id"], node_id, tenant_id, company_id))
                        self._event(db, run, subject_id, "node.waiting", node_id, {"execution_job_id": output["execution_job_id"]})
                    break
                if len(canonical_json(output).encode()) > 65536:
                    raise ValueError("workflow node output exceeds 64 KiB")
                outputs[node_id] = output
                completed.add(node_id)
                with self._db() as db:
                    db.execute("BEGIN IMMEDIATE")
                    db.execute("UPDATE workflow_run_nodes SET status='succeeded',input_json=?,output_json=?,started_at=?,finished_at=? WHERE run_id=? AND node_id=? AND tenant_id=? AND company_id=?",
                        (canonical_json(node_input), canonical_json(output), _now(), _now(), run["run_id"], node_id, tenant_id, company_id))
                    self._event(db, run, subject_id, "node.succeeded", node_id,
                                {"output_hash": hashlib.sha256(canonical_json(output).encode()).hexdigest()})
        except Exception as exc:  # noqa: BLE001 - persist node/action failures as durable run failures
            run["status"] = "failed"
            with self._db() as db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("UPDATE workflow_run_nodes SET status='failed',error_code=?,finished_at=? WHERE run_id=? AND node_id=? AND tenant_id=? AND company_id=?",
                           (type(exc).__name__[:64], _now(), run["run_id"], node_id, tenant_id, company_id))
                db.execute("UPDATE workflow_run_nodes SET status='skipped',finished_at=? WHERE run_id=? AND status='queued' AND tenant_id=? AND company_id=?",
                           (_now(), run["run_id"], tenant_id, company_id))
                self._event(db, run, subject_id, "node.failed", node_id, {"error_code": type(exc).__name__})
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("UPDATE workflow_runs SET status=?,outputs_json=?,updated_at=? WHERE run_id=? AND tenant_id=? AND company_id=?",
                (run["status"], canonical_json(outputs), _now(), run["run_id"], tenant_id, company_id))
            self._event(db, run, subject_id, "run." + run["status"], payload={"completed_nodes": len(completed)})
        return self.get(run["run_id"], tenant_id, company_id), True

    @staticmethod
    def pending_job_reference(job_id: str, state: str) -> dict[str, Any]:
        """Build the exact internal marker used to suspend a workflow node."""
        value = {
            "_agentman_pending_job": True,
            "execution_job_id": job_id,
            "execution_state": state,
        }
        if not DurableWorkflowRuntime._is_pending_job(value):
            raise ValueError("invalid durable execution job reference")
        return value

    @staticmethod
    def _is_pending_job(value: Any) -> bool:
        """Recognize only durable-job references emitted by the trusted API adapter."""
        if not isinstance(value, dict) or value.get("_agentman_pending_job") is not True:
            return False
        if set(value) != {"_agentman_pending_job", "execution_job_id", "execution_state"}:
            return False
        job_id = value.get("execution_job_id")
        if not isinstance(job_id, str):
            return False
        try:
            if str(uuid.UUID(job_id)) != job_id:
                return False
        except (ValueError, AttributeError):
            return False
        state = value.get("execution_state")
        return isinstance(state, str) and state in {
            "queued", "leased", "running", "cancel_requested",
            "succeeded", "failed", "cancelled", "timed_out",
        }

    @staticmethod
    def _ordered_nodes(definition: dict[str, Any]) -> list[str]:
        nodes = {node["node_id"]: node for node in definition["nodes"]}
        incoming = {node_id: [] for node_id in nodes}
        outgoing = {node_id: [] for node_id in nodes}
        for edge in definition["edges"]:
            incoming[edge["target_node_id"]].append(edge)
            outgoing[edge["source_node_id"]].append(edge)
        indegree = {node_id: sum(1 for edge in incoming[node_id] if edge["kind"] != "loop_back") for node_id in nodes}
        ready = sorted(node_id for node_id, count in indegree.items() if count == 0)
        ordered: list[str] = []
        while ready:
            current = ready.pop(0)
            ordered.append(current)
            for edge in outgoing[current]:
                if edge["kind"] == "loop_back":
                    continue
                target = edge["target_node_id"]
                indegree[target] -= 1
                if indegree[target] == 0:
                    ready.append(target)
                    ready.sort()
        if len(ordered) != len(nodes):
            raise ValueError("workflow graph contains a non-loop cycle")
        if not ordered or ordered[0] != definition["entry_node_id"]:
            raise ValueError("workflow entry node must be the first executable node")
        return ordered

    def _claim_resume_lease(self, run_id: str, tenant_id: str, company_id: str,
                            lease_token: str, lease_seconds: int = 900) -> bool:
        if isinstance(lease_seconds, bool) or not isinstance(lease_seconds, int) or not 30 <= lease_seconds <= 3600:
            raise ValueError("workflow resume lease must be between 30 and 3600 seconds")
        now = datetime.now(UTC)
        expires = (now + timedelta(seconds=lease_seconds)).isoformat()
        now_text = now.isoformat()
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT tenant_id,company_id,expires_at FROM workflow_resume_leases WHERE run_id=?",
                (run_id,),
            ).fetchone()
            if row is not None and (row["tenant_id"] != tenant_id or row["company_id"] != company_id):
                raise WorkflowRunNotFound(run_id)
            if row is not None and row["expires_at"] > now_text:
                return False
            if row is None:
                db.execute(
                    "INSERT INTO workflow_resume_leases(run_id,tenant_id,company_id,lease_token,expires_at,attempt,updated_at) VALUES(?,?,?,?,?,1,?)",
                    (run_id,tenant_id,company_id,lease_token,expires,now_text),
                )
            else:
                changed = db.execute(
                    "UPDATE workflow_resume_leases SET lease_token=?,expires_at=?,attempt=attempt+1,updated_at=? WHERE run_id=? AND tenant_id=? AND company_id=? AND expires_at<=?",
                    (lease_token,expires,now_text,run_id,tenant_id,company_id,now_text),
                ).rowcount
                if changed != 1:
                    return False
        return True

    def _renew_resume_lease(self, run_id: str, tenant_id: str, company_id: str,
                            lease_token: str, lease_seconds: int = 900) -> bool:
        now = datetime.now(UTC)
        expires = (now + timedelta(seconds=lease_seconds)).isoformat()
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            changed = db.execute(
                "UPDATE workflow_resume_leases SET expires_at=?,updated_at=? WHERE run_id=? AND tenant_id=? AND company_id=? AND lease_token=? AND expires_at>?",
                (expires,now.isoformat(),run_id,tenant_id,company_id,lease_token,now.isoformat()),
            ).rowcount
        return changed == 1

    def _owns_resume_lease(self, run_id: str, tenant_id: str, company_id: str,
                           lease_token: str) -> bool:
        with self._db() as db:
            row = db.execute(
                "SELECT 1 FROM workflow_resume_leases WHERE run_id=? AND tenant_id=? AND company_id=? AND lease_token=? AND expires_at>?",
                (run_id,tenant_id,company_id,lease_token,datetime.now(UTC).isoformat()),
            ).fetchone()
        return row is not None

    def _release_resume_lease(self, run_id: str, tenant_id: str, company_id: str,
                              lease_token: str) -> bool:
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            changed = db.execute(
                "DELETE FROM workflow_resume_leases WHERE run_id=? AND tenant_id=? AND company_id=? AND lease_token=?",
                (run_id,tenant_id,company_id,lease_token),
            ).rowcount
        return changed == 1

    def resume(self, run_id: str, artifact: Any, tenant_id: str, company_id: str,
               subject_id: str, job: dict[str, Any], context: dict[str, Any]):
        current = self.get(run_id, tenant_id, company_id)
        if current["status"] == "succeeded":
            return current, False
        lease_token = str(uuid.uuid4())
        if not self._claim_resume_lease(run_id, tenant_id, company_id, lease_token):
            return current, False
        try:
            return self._resume_unfenced(run_id, artifact, tenant_id, company_id,
                                         subject_id, job, context, lease_token)
        finally:
            self._release_resume_lease(run_id, tenant_id, company_id, lease_token)

    def _resume_unfenced(self, run_id: str, artifact: Any, tenant_id: str, company_id: str,
                         subject_id: str, job: dict[str, Any], context: dict[str, Any],
                         lease_token: str):
        current = self.get(run_id, tenant_id, company_id)
        if current["status"] == "succeeded":
            return current, False
        if current["status"] != "waiting":
            raise WorkflowRunConflict("workflow run is not waiting for a capability job")
        if current["subject_id"] != subject_id:
            raise WorkflowRunNotFound(run_id)
        if current["workflow_hash"] != artifact.content_hash:
            raise WorkflowRunConflict("workflow artifact hash changed")
        waiting = [node for node in current["nodes"] if node["status"] == "waiting"]
        if len(waiting) != 1:
            raise WorkflowRunConflict("workflow must have exactly one waiting capability node")
        node = waiting[0]
        marker = node["output"]
        if not self._is_pending_job(marker) or job.get("job_id") != marker["execution_job_id"]:
            raise WorkflowRunConflict("job does not match the waiting workflow node")
        if (job.get("tenant_id") != tenant_id or job.get("subject_id") != subject_id
                or job.get("correlation_id") != run_id):
            raise WorkflowRunNotFound(run_id)
        if job.get("state") in {"queued", "leased", "running", "cancel_requested"}:
            return current, False
        if job.get("state") not in {"succeeded", "failed", "cancelled", "timed_out"}:
            raise WorkflowRunConflict("capability job has an unknown terminal state")
        definition = artifact.definition
        nodes = {item["node_id"]: item for item in definition["nodes"]}
        node_def = nodes.get(node["node_id"])
        if node_def is None or node_def.get("type") != "tool":
            raise WorkflowRunConflict("waiting node is absent from the immutable workflow")
        capability_ref = node_def.get("capability_ref", "")
        if job.get("workload_ref") != "capability:" + capability_ref:
            raise WorkflowRunConflict("capability job does not match the pinned workflow node")
        outputs = dict(current["outputs"])
        run = {"run_id": run_id, "tenant_id": tenant_id, "company_id": company_id,
               "subject_id": subject_id, "workflow_id": current["workflow_id"],
               "workflow_version": current["workflow_version"], "workflow_hash": current["workflow_hash"]}
        if job["state"] != "succeeded":
            final_state = "cancelled" if job["state"] == "cancelled" else "failed"
            with self._db() as db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("UPDATE workflow_run_nodes SET status=?,error_code=?,finished_at=? WHERE run_id=? AND node_id=? AND tenant_id=? AND company_id=?",
                    ("cancelled" if final_state == "cancelled" else "failed", job.get("error_code") or job["state"],
                     _now(), run_id, node["node_id"], tenant_id, company_id))
                db.execute("UPDATE workflow_run_nodes SET status='skipped',finished_at=? WHERE run_id=? AND status='queued' AND tenant_id=? AND company_id=?",
                    (_now(), run_id, tenant_id, company_id))
                db.execute("UPDATE workflow_runs SET status=?,updated_at=? WHERE run_id=? AND tenant_id=? AND company_id=?",
                    (final_state, _now(), run_id, tenant_id, company_id))
                self._event(db, run, subject_id, "node." + final_state, node["node_id"], {"job_id": job["job_id"], "error_code": job.get("error_code")})
                self._event(db, run, subject_id, "run." + final_state, payload={"job_id": job["job_id"]})
            return self.get(run_id, tenant_id, company_id), True
        result = job.get("result")
        capability_id, separator, capability_version = capability_ref.rpartition("@")
        if (not separator or not isinstance(result, dict) or result.get("capability_id") != capability_id
                or result.get("version") != capability_version or not isinstance(result.get("output"), dict)):
            raise WorkflowRunConflict("completed job result does not match the pinned capability contract")
        output = result["output"]
        if len(canonical_json(output).encode()) > 65536:
            raise WorkflowRunConflict("completed capability output exceeds workflow bounds")
        outputs[node["node_id"]] = output
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("UPDATE workflow_run_nodes SET status='succeeded',output_json=?,finished_at=? WHERE run_id=? AND node_id=? AND tenant_id=? AND company_id=? AND status='waiting'",
                (canonical_json(output), _now(), run_id, node["node_id"], tenant_id, company_id))
            self._event(db, run, subject_id, "node.succeeded", node["node_id"],
                        {"job_id": job["job_id"], "output_hash": hashlib.sha256(canonical_json(output).encode()).hexdigest()})
        completed = {item["node_id"] for item in current["nodes"] if item["status"] == "succeeded"}
        completed.add(node["node_id"])
        run["status"] = "running"
        node_id = node["node_id"]
        try:
            for node_id in self._ordered_nodes(definition):
                if node_id in completed:
                    continue
                if not self._renew_resume_lease(run_id, tenant_id, company_id, lease_token):
                    raise WorkflowRunConflict("workflow resume lease was lost")
                node_def = nodes[node_id]
                allowed = {edge["source_node_id"] for edge in definition["edges"]
                           if edge["target_node_id"] == node_id and edge["kind"] != "loop_back"}
                if any(source not in completed for source in allowed):
                    raise ValueError("workflow predecessor has not completed")
                node_input = current["input"] if node_def["type"] == "trigger" else _resolve(node_def.get("input", {}), outputs, allowed)
                if node_def["type"] == "trigger":
                    node_output = {"accepted": True, "input": current["input"]}
                else:
                    node_output = self.actions["capability:" + node_def["capability_ref"]](node_input,
                        {**context, "tenant_id": tenant_id, "company_id": company_id, "subject_id": subject_id,
                         "run_id": run_id, "node_id": node_id, "workflow_id": artifact.workflow_id,
                         "workflow_version": artifact.version,
                         "idempotency_key": hashlib.sha256((run_id + ":" + node_id).encode()).hexdigest()})
                if not self._owns_resume_lease(run_id, tenant_id, company_id, lease_token):
                    raise WorkflowRunConflict("workflow resume lease was lost during action execution")
                if not isinstance(node_output, dict):
                    raise TypeError("workflow action must return an object")
                if self._is_pending_job(node_output):
                    run["status"] = "waiting"
                    with self._db() as db:
                        db.execute("BEGIN IMMEDIATE")
                        db.execute("UPDATE workflow_run_nodes SET status='waiting',input_json=?,output_json=?,started_at=? WHERE run_id=? AND node_id=? AND tenant_id=? AND company_id=?",
                            (canonical_json(node_input), canonical_json(node_output), _now(), run_id, node_id, tenant_id, company_id))
                        self._event(db, run, subject_id, "node.waiting", node_id, {"execution_job_id": node_output["execution_job_id"]})
                    break
                if len(canonical_json(node_output).encode()) > 65536:
                    raise ValueError("workflow node output exceeds 64 KiB")
                outputs[node_id] = node_output
                completed.add(node_id)
                with self._db() as db:
                    db.execute("BEGIN IMMEDIATE")
                    db.execute("UPDATE workflow_run_nodes SET status='succeeded',input_json=?,output_json=?,started_at=?,finished_at=? WHERE run_id=? AND node_id=? AND tenant_id=? AND company_id=?",
                        (canonical_json(node_input), canonical_json(node_output), _now(), _now(), run_id, node_id, tenant_id, company_id))
                    self._event(db, run, subject_id, "node.succeeded", node_id,
                                {"output_hash": hashlib.sha256(canonical_json(node_output).encode()).hexdigest()})
        except Exception as exc:  # noqa: BLE001 - persist node/action failures as durable run failures
            run["status"] = "failed"
            with self._db() as db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("UPDATE workflow_run_nodes SET status='failed',error_code=?,finished_at=? WHERE run_id=? AND node_id=? AND tenant_id=? AND company_id=?",
                    (type(exc).__name__[:64], _now(), run_id, node_id, tenant_id, company_id))
                db.execute("UPDATE workflow_run_nodes SET status='skipped',finished_at=? WHERE run_id=? AND status='queued' AND tenant_id=? AND company_id=?",
                    (_now(), run_id, tenant_id, company_id))
                self._event(db, run, subject_id, "node.failed", node_id, {"error_code": type(exc).__name__})
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("UPDATE workflow_runs SET status=?,outputs_json=?,updated_at=? WHERE run_id=? AND tenant_id=? AND company_id=?",
                (run["status"], canonical_json(outputs), _now(), run_id, tenant_id, company_id))
            self._event(db, run, subject_id, "run." + run["status"], payload={"completed_nodes": len(completed)})
        return self.get(run_id, tenant_id, company_id), True

    def get(self, run_id, tenant_id, company_id):
        with self._db() as db:
            row=db.execute("SELECT * FROM workflow_runs WHERE run_id=? AND tenant_id=? AND company_id=?",
                           (run_id,tenant_id,company_id)).fetchone()
            if row is None: raise WorkflowRunNotFound(run_id)
            nodes=db.execute("SELECT * FROM workflow_run_nodes WHERE run_id=? AND tenant_id=? AND company_id=? ORDER BY rowid",
                             (run_id,tenant_id,company_id)).fetchall()
        return {**dict(row),"input":json.loads(row["input_json"]),"outputs":json.loads(row["outputs_json"]),
                "nodes":[{**dict(n),"input":json.loads(n["input_json"]),
                          "output":json.loads(n["output_json"]) if n["output_json"] else None} for n in nodes]}

    def list(self,tenant_id,company_id,limit=50,offset=0):
        if not 1<=limit<=100 or offset<0: raise ValueError("invalid pagination")
        with self._db() as db:
            rows=db.execute("SELECT run_id FROM workflow_runs WHERE tenant_id=? AND company_id=? ORDER BY created_at DESC LIMIT ? OFFSET ?",
                            (tenant_id,company_id,limit,offset)).fetchall()
        return [self.get(r["run_id"],tenant_id,company_id) for r in rows]

    def events(self,run_id,tenant_id,company_id,limit=200):
        self.get(run_id,tenant_id,company_id)
        if not 1<=limit<=500: raise ValueError("invalid event limit")
        with self._db() as db:
            rows=db.execute("SELECT * FROM workflow_run_events WHERE run_id=? AND tenant_id=? AND company_id=? ORDER BY created_at,event_id LIMIT ?",
                            (run_id,tenant_id,company_id,limit)).fetchall()
        return [{**dict(r),"payload":json.loads(r["payload_json"])} for r in rows]
