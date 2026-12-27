"""Bounded, caller-scoped reconciliation of terminal workflow capability jobs.

Clients invoke this sweep after reconnecting to recover terminal jobs whose
completion notification was missed. Artifact and job resolution stays scoped.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .workflow_runtime import DurableWorkflowRuntime

TERMINAL_JOB_STATES = frozenset({"succeeded", "failed", "cancelled", "timed_out"})


class WorkflowRecoveryCoordinator:
    def __init__(self, runtime: DurableWorkflowRuntime, jobs: Any, artifacts: Any) -> None:
        self.runtime = runtime
        self.jobs = jobs
        self.artifacts = artifacts

    def reconcile(
        self, *, tenant_id: str, company_id: str, subject_id: str,
        register_actions: Callable[[Any], None], context: dict[str, Any], limit: int = 25,
    ) -> dict[str, Any]:
        if not all(isinstance(value, str) and value.strip()
                   for value in (tenant_id, company_id, subject_id)):
            raise ValueError("tenant, company and subject are required")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
            raise ValueError("limit must be between 1 and 100")
        if not isinstance(context, dict):
            raise TypeError("workflow recovery context must be an object")

        counters = {"scanned": 0, "owned": 0, "resumed": 0, "pending": 0,
                    "not_waiting": 0, "conflicted": 0, "failed": 0}
        outcomes: list[dict[str, str]] = []
        runs = self.runtime.list(tenant_id, company_id, limit, 0)
        counters["scanned"] = len(runs)
        for run in runs:
            run_id = run.get("run_id")
            if run.get("subject_id") != subject_id:
                continue
            counters["owned"] += 1
            if run.get("status") != "waiting":
                counters["not_waiting"] += 1
                continue
            waiting = [node for node in run.get("nodes", []) if node.get("status") == "waiting"]
            if len(waiting) != 1:
                counters["conflicted"] += 1
                outcomes.append({"run_id": str(run_id), "outcome": "invalid_wait_state"})
                continue
            marker = waiting[0].get("output")
            if (not isinstance(marker, dict) or marker.get("_agentman_pending_job") is not True
                    or not isinstance(marker.get("execution_job_id"), str)
                    or not marker["execution_job_id"].strip()):
                counters["conflicted"] += 1
                outcomes.append({"run_id": str(run_id), "outcome": "invalid_job_marker"})
                continue
            try:
                job = self.jobs.get(marker["execution_job_id"], tenant_id)
                if job.get("state") not in TERMINAL_JOB_STATES:
                    counters["pending"] += 1
                    continue
                artifact = self.artifacts.get(
                    tenant_id, run["workflow_id"], run["workflow_version"]
                )
                if artifact.content_hash != run.get("workflow_hash"):
                    counters["conflicted"] += 1
                    outcomes.append({"run_id": str(run_id), "outcome": "artifact_hash_mismatch"})
                    continue
                register_actions(artifact)
                run_context = {
                    **context,
                    "agent_ref": artifact.definition.get("agent_ref"),
                }
                result, resumed = self.runtime.resume(
                    run_id, artifact, tenant_id, company_id, subject_id, job, run_context
                )
                if resumed:
                    counters["resumed"] += 1
                    outcome = result.get("status", "resumed")
                else:
                    counters["not_waiting"] += 1
                    outcome = "already_processed"
                outcomes.append({"run_id": str(run_id), "outcome": str(outcome)})
            except Exception as exc:  # noqa: BLE001 - isolate each failed run so the bounded sweep continues
                counters["failed"] += 1
                outcomes.append({"run_id": str(run_id), "outcome": "recovery_error",
                                 "error_code": type(exc).__name__[:64]})
        return {**counters, "outcomes": outcomes, "limit": limit}
