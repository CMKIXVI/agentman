from types import SimpleNamespace

import pytest

from app.workflow_recovery import WorkflowRecoveryCoordinator


class Runtime:
    def __init__(self):
        self.resume_context = None

    def list(self, tenant_id, company_id, limit, offset):
        return [{
            "run_id": "run-1",
            "subject_id": "subject-1",
            "status": "waiting",
            "workflow_id": "workflow.demo",
            "workflow_version": "1.0.0",
            "workflow_hash": "workflow-hash",
            "nodes": [{
                "status": "waiting",
                "output": {
                    "_agentman_pending_job": True,
                    "execution_job_id": "job-1",
                },
            }],
        }]

    def resume(self, run_id, artifact, tenant_id, company_id, subject_id, job, context):
        self.resume_context = context
        return {"status": "succeeded"}, True


class Jobs:
    def get(self, job_id, tenant_id):
        return {"job_id": job_id, "tenant_id": tenant_id, "state": "succeeded"}


class Artifacts:
    def __init__(self, definition):
        self.artifact = SimpleNamespace(
            content_hash="workflow-hash",
            definition=definition,
        )

    def get(self, tenant_id, workflow_id, version):
        return self.artifact


@pytest.mark.parametrize(
    ("definition", "expected"),
    [
        ({"agent_ref": "sales.agent@1.2.3"}, "sales.agent@1.2.3"),
        ({}, None),
    ],
)
def test_recovery_restores_agent_pin_into_resume_context(definition, expected):
    runtime = Runtime()
    coordinator = WorkflowRecoveryCoordinator(runtime, Jobs(), Artifacts(definition))

    result = coordinator.reconcile(
        tenant_id="tenant-1",
        company_id="company-1",
        subject_id="subject-1",
        register_actions=lambda artifact: None,
        context={"principal": "principal"},
    )

    assert result["resumed"] == 1
    assert runtime.resume_context == {
        "principal": "principal",
        "agent_ref": expected,
    }
