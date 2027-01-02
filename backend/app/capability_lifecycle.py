"""Tenant-scoped capability activation, dependency and retirement governance."""
from __future__ import annotations

import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .capability_registry import CapabilityNotFoundError, CapabilityRegistry


class CapabilityLifecycleConflict(Exception):
    """Optimistic revision or lifecycle transition conflict."""
class CapabilityDependencyError(Exception):
    """Dependency is invalid, cyclic, or not active."""

class CapabilityLifecycle:
    STATES=frozenset({"draft","active","retired"})
    def __init__(self,database_path: str|Path,registry: CapabilityRegistry):
        self.database_path=str(database_path);self.registry=registry;self._memory=self.database_path==":memory:"
        self._dsn=f"file:agentman-lifecycle-{uuid.uuid4().hex}?mode=memory&cache=shared" if self._memory else self.database_path
        self._keeper=sqlite3.connect(self._dsn,uri=True,timeout=10) if self._memory else None;self._closed=False
        if not self._memory:Path(self.database_path).parent.mkdir(parents=True,exist_ok=True)
        self._initialize()
    @staticmethod
    def _now():return datetime.now(UTC).isoformat()
    def close(self):
        if self._closed:return
        self._closed=True
        if self._keeper is not None:self._keeper.close();self._keeper=None
    def _connect(self):
        if self._closed:raise RuntimeError("capability lifecycle is closed")
        db=sqlite3.connect(self._dsn,uri=self._memory,timeout=10);db.row_factory=sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON");db.execute("PRAGMA busy_timeout=10000");return db
    @contextmanager
    def _connection(self)->Iterator[sqlite3.Connection]:
        db=self._connect()
        try:yield db;db.commit()
        except Exception:db.rollback();raise
        finally:db.close()
    def _initialize(self):
        with self._connection() as db:
            if not self._memory:db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
            CREATE TABLE IF NOT EXISTS capability_lifecycle(
              tenant_id TEXT NOT NULL,capability_id TEXT NOT NULL,version TEXT NOT NULL,
              state TEXT NOT NULL CHECK(state IN ('draft','active','retired')),
              revision INTEGER NOT NULL CHECK(revision>0),updated_by TEXT NOT NULL,updated_at TEXT NOT NULL,
              PRIMARY KEY(tenant_id,capability_id,version));
            CREATE TABLE IF NOT EXISTS capability_dependencies(
              tenant_id TEXT NOT NULL,capability_id TEXT NOT NULL,version TEXT NOT NULL,
              dependency_id TEXT NOT NULL,dependency_version TEXT NOT NULL,created_at TEXT NOT NULL,
              PRIMARY KEY(tenant_id,capability_id,version,dependency_id,dependency_version),
              FOREIGN KEY(tenant_id,capability_id,version) REFERENCES capability_lifecycle(tenant_id,capability_id,version) ON DELETE CASCADE);
            CREATE INDEX IF NOT EXISTS idx_capability_lifecycle_state ON capability_lifecycle(tenant_id,capability_id,state,version);
            CREATE TABLE IF NOT EXISTS capability_lifecycle_events(
              event_id TEXT PRIMARY KEY,tenant_id TEXT NOT NULL,capability_id TEXT NOT NULL,version TEXT NOT NULL,
              from_state TEXT,to_state TEXT NOT NULL,revision INTEGER NOT NULL,actor_id TEXT NOT NULL,reason TEXT NOT NULL,created_at TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS idx_capability_lifecycle_history ON capability_lifecycle_events(tenant_id,capability_id,version,created_at);
            CREATE TRIGGER IF NOT EXISTS capability_lifecycle_events_no_update BEFORE UPDATE ON capability_lifecycle_events
              BEGIN SELECT RAISE(ABORT,'lifecycle events are append-only'); END;
            CREATE TRIGGER IF NOT EXISTS capability_lifecycle_events_no_delete BEFORE DELETE ON capability_lifecycle_events
              BEGIN SELECT RAISE(ABORT,'lifecycle events are append-only'); END;
            """)
    @staticmethod
    def _key(tenant,capability_id,version):
        if not all(isinstance(v,str) and v.strip() and len(v)<=128 for v in (tenant,capability_id,version)):raise ValueError("tenant, capability and version are required")
        return tenant,capability_id,version
    def _ensure(self,db,key,actor):
        tenant,capability_id,version=key;self.registry.get(capability_id,version,tenant)
        row=db.execute("SELECT * FROM capability_lifecycle WHERE tenant_id=? AND capability_id=? AND version=?",key).fetchone()
        if row is None:
            now=self._now()
            db.execute("INSERT INTO capability_lifecycle VALUES(?,?,?,'draft',1,?,?)",(*key,actor,now))
            db.execute("INSERT INTO capability_lifecycle_events VALUES(?,?,?,?,NULL,'draft',1,?,'registered',?)",(str(uuid.uuid4()),*key,actor,now))
            row=db.execute("SELECT * FROM capability_lifecycle WHERE tenant_id=? AND capability_id=? AND version=?",key).fetchone()
        return row
    def get(self,tenant,capability_id,version)->dict[str,Any]:
        key=self._key(tenant,capability_id,version);record=self.registry.get(capability_id,version,tenant)
        with self._connection() as db:
            row=db.execute("SELECT * FROM capability_lifecycle WHERE tenant_id=? AND capability_id=? AND version=?",key).fetchone()
            deps=db.execute("SELECT dependency_id,dependency_version FROM capability_dependencies WHERE tenant_id=? AND capability_id=? AND version=? ORDER BY dependency_id,dependency_version",key).fetchall()
        return {"tenant_id":tenant,"capability_id":capability_id,"version":version,"content_hash":record.content_hash,"state":row["state"] if row else "draft","revision":row["revision"] if row else 0,"dependencies":[{"capability_id":d["dependency_id"],"version":d["dependency_version"]} for d in deps],"updated_by":row["updated_by"] if row else None,"updated_at":row["updated_at"] if row else None}
    def _cycle(self,db,tenant,start,deps):
        stack=list(deps);seen=set()
        while stack:
            node=stack.pop()
            if node==start:return True
            if node in seen:continue
            seen.add(node)
            rows=db.execute("SELECT dependency_id,dependency_version FROM capability_dependencies WHERE tenant_id=? AND capability_id=? AND version=?",(tenant,*node)).fetchall()
            stack.extend((r["dependency_id"],r["dependency_version"]) for r in rows)
        return False
    def set_dependencies(self,tenant,capability_id,version,dependencies,actor,expected_revision=None):
        key=self._key(tenant,capability_id,version)
        if not isinstance(dependencies,list) or len(dependencies)>64:raise ValueError("dependencies must contain at most 64 entries")
        normalized=[]
        for item in dependencies:
            if not isinstance(item,dict) or set(item)!={"capability_id","version"}:raise ValueError("dependency requires capability_id and version")
            dep=(item["capability_id"],item["version"])
            if not all(isinstance(v,str) and v.strip() and len(v)<=128 for v in dep):raise ValueError("invalid dependency identity")
            if dep==(capability_id,version) or dep in normalized:raise CapabilityDependencyError("self or duplicate dependency")
            self.registry.get(dep[0],dep[1],tenant);normalized.append(dep)
        with self._connection() as db:
            db.execute("BEGIN IMMEDIATE");row=self._ensure(db,key,actor)
            if row["state"]=="active":raise CapabilityLifecycleConflict("deactivate before changing dependencies")
            if expected_revision is not None and row["revision"]!=expected_revision:raise CapabilityLifecycleConflict("lifecycle revision changed")
            if self._cycle(db,tenant,(capability_id,version),normalized):raise CapabilityDependencyError("dependency graph contains a cycle")
            db.execute("DELETE FROM capability_dependencies WHERE tenant_id=? AND capability_id=? AND version=?",key)
            now=self._now()
            for dep_id,dep_version in normalized:db.execute("INSERT INTO capability_dependencies VALUES(?,?,?,?,?,?)",(*key,dep_id,dep_version,now))
            db.execute("UPDATE capability_lifecycle SET revision=?,updated_by=?,updated_at=? WHERE tenant_id=? AND capability_id=? AND version=?",(row["revision"]+1,actor,now,*key))
        return self.get(*key)
    def _dependencies_active(self,db,tenant,capability_id,version):
        deps=db.execute("SELECT dependency_id,dependency_version FROM capability_dependencies WHERE tenant_id=? AND capability_id=? AND version=?",(tenant,capability_id,version)).fetchall()
        for dep in deps:
            row=db.execute("SELECT state FROM capability_lifecycle WHERE tenant_id=? AND capability_id=? AND version=?",(tenant,dep["dependency_id"],dep["dependency_version"])).fetchone()
            if row is None or row["state"]!="active":return False
        return True
    def transition(self,tenant,capability_id,version,target,actor,reason="operator",expected_revision=None):
        key=self._key(tenant,capability_id,version)
        if target not in self.STATES:raise ValueError("unsupported lifecycle state")
        if not isinstance(actor,str) or not actor.strip() or len(actor)>128:raise ValueError("actor identity is required")
        if not isinstance(reason,str) or not reason.strip() or len(reason)>512:raise ValueError("reason is required")
        with self._connection() as db:
            db.execute("BEGIN IMMEDIATE");row=self._ensure(db,key,actor);old=row["state"]
            if expected_revision is not None and row["revision"]!=expected_revision:raise CapabilityLifecycleConflict("lifecycle revision changed")
            if old=="retired" and target!="retired":raise CapabilityLifecycleConflict("retired versions cannot be reactivated")
            if old=="active" and target=="draft":raise CapabilityLifecycleConflict("active versions must be retired")
            if target=="active" and not self._dependencies_active(db,tenant,capability_id,version):raise CapabilityDependencyError("all dependencies must be active")
            if old==target:return self.get(*key)
            now=self._now();revision=row["revision"]+1
            db.execute("UPDATE capability_lifecycle SET state=?,revision=?,updated_by=?,updated_at=? WHERE tenant_id=? AND capability_id=? AND version=?",(target,revision,actor,now,*key))
            db.execute("INSERT INTO capability_lifecycle_events VALUES(?,?,?,?,?,?,?,?,?,?)",(str(uuid.uuid4()),*key,old,target,revision,actor,reason,now))
        return self.get(*key)
    def resolve(self,tenant,capability_id,version=None):
        with self._connection() as db:
            query="SELECT * FROM capability_lifecycle WHERE tenant_id=? AND capability_id=? AND state='active'";params=(tenant,capability_id)
            if version:query+=" AND version=?";params+=(version,)
            else:query+=" ORDER BY updated_at DESC,version DESC"
            for row in db.execute(query,params).fetchall():
                if self._dependencies_active(db,tenant,capability_id,row["version"]):
                    rec=self.registry.get(capability_id,row["version"],tenant)
                    return {"tenant_id":tenant,"capability_id":capability_id,"version":row["version"],"content_hash":rec.content_hash,"state":"active","revision":row["revision"]}
        raise CapabilityNotFoundError(f"No active capability version resolves for {capability_id}")
    def list_events(self,tenant,capability_id,version,limit=100):
        if not 1<=limit<=200:raise ValueError("limit must be between 1 and 200")
        key=self._key(tenant,capability_id,version);self.registry.get(capability_id,version,tenant)
        with self._connection() as db:
            rows=db.execute("SELECT * FROM capability_lifecycle_events WHERE tenant_id=? AND capability_id=? AND version=? ORDER BY created_at,event_id LIMIT ?",(*key,limit)).fetchall()
        return [dict(row) for row in rows]
