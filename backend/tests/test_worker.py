from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event, Thread, Timer

import pytest
from auth_helpers import configure_test_access
from fastapi.testclient import TestClient

from app.execution import DeterministicFakeProvider
from app.execution_jobs import JobConflictError, JobLeaseError, JobNotFoundError
from app.main import create_app
from app.worker import (
    CapabilityInvocationContext,
    ExecutionJobWorker,
    _run_capability_handler_isolated,
)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv(
        "AGENTMAN_JOB_ALLOWED_HANDLERS",
        json.dumps([{
            "workload_kind": "provider_invocation",
            "handler_id": "provider.fake",
            "handler_version": "1.0.0",
        }]),
    )
    monkeypatch.setenv("AGENTMAN_CAPABILITY_HANDLERS", json.dumps([{
        "capability_id": "crm.contact.read", "version": "1.0.0",
        "workload_kind": "provider_invocation", "handler_id": "provider.fake",
        "handler_version": "1.0.0",
    }]))
    app = configure_test_access(create_app(str(tmp_path / "worker.sqlite3")))
    app.state.executions.providers["provider.fake"] = DeterministicFakeProvider()
    return TestClient(app)


def create_agent(client):
    root = Path(__file__).resolve().parents[2]
    manifest = json.loads((root / "examples" / "agent-manifest-v1.json").read_text())
    manifest["agent_id"] = "runtime.test"
    manifest["model_binding"]["provider_id"] = "provider.fake"
    manifest["tools"] = []
    response = client.post("/v1/agents", json={"manifest": manifest})
    assert response.status_code == 201


def submit(client, key="worker-test-job"):
    return client.post(
        "/v1/agents/runtime.test/versions/1.0.0/jobs",
        headers={"Idempotency-Key": key},
        json={"input": {"prompt": "hello"}, "max_output_tokens": 64},
    )


def make_worker(
    client, worker_id="test-worker", capability_handlers=None, secret_broker=None, lease_seconds=6
):
    state = client.app.state
    return ExecutionJobWorker(
        state.execution_jobs, state.registry, state.executions,
        capabilities=state.capabilities, admissions=state.agent_capability_admissions,
        capability_handlers=capability_handlers,
        secret_broker=secret_broker,
        worker_id=worker_id, lease_seconds=lease_seconds, poll_interval_seconds=0.05,
    )


def test_worker_dispatches_registered_provider_job(client):
    create_agent(client)
    submitted = submit(client)
    assert submitted.status_code == 202

    worker = make_worker(client)
    assert worker.run_once() is True
    job = client.get(f"/v1/execution-jobs/{submitted.json()['job_id']}").json()
    assert job["state"] == "succeeded"
    assert job["result"]["execution"]["provider_id"] == "provider.fake"
    assert job["result"]["execution"]["output"]["input"] == {"prompt": "hello"}
    assert worker.run_once() is False


def test_worker_rejects_sandbox_workload(client):
    worker = make_worker(client)
    sandbox_job = {
        "workload_kind": "sandbox_workload",
        "handler_id": "sandbox.gvisor",
        "handler_version": "1.0.0",
    }
    with pytest.raises(ValueError, match="does not support"):
        worker._dispatch(sandbox_job)


def test_worker_fails_closed_when_workload_hash_changes(client):
    create_agent(client)
    submitted = submit(client, "worker-hash-test")
    job_id = submitted.json()["job_id"]
    with client.app.state.execution_jobs._connect() as connection:
        connection.execute(
            "UPDATE execution_jobs SET workload_hash=? WHERE job_id=?",
            (hashlib.sha256(b"tampered").hexdigest(), job_id),
        )
    assert make_worker(client).run_once() is True
    job = client.get(f"/v1/execution-jobs/{job_id}").json()
    assert job["state"] == "failed"
    assert job["error_code"] == "provider_execution_failed"


def test_worker_executes_openai_provider_job_through_mocked_http(tmp_path, monkeypatch):
    monkeypatch.setenv(
        "AGENTMAN_JOB_ALLOWED_HANDLERS",
        json.dumps([{
            "workload_kind": "provider_invocation",
            "handler_id": "provider.openai",
            "handler_version": "1.0.0",
        }]),
    )
    monkeypatch.setenv("AGENTMAN_OPENAI_API_KEY", "test-only-secret")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("AGENTMAN_OPENAI_INPUT_USD_PER_MILLION", raising=False)
    monkeypatch.delenv("AGENTMAN_OPENAI_OUTPUT_USD_PER_MILLION", raising=False)

    class MockHTTPResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def read(self, _size=-1):
            return json.dumps({
                "choices": [{"message": {"content": "worker provider result"}}],
                "usage": {"prompt_tokens": 11, "completion_tokens": 4},
            }).encode()

    monkeypatch.setattr(
        "app.openai_provider.urlopen",
        lambda *_args, **_kwargs: MockHTTPResponse(),
    )
    app = configure_test_access(create_app(str(tmp_path / "openai-worker.sqlite3")))
    client = TestClient(app)

    root = Path(__file__).resolve().parents[2]
    manifest = json.loads((root / "examples" / "agent-manifest-v1.json").read_text())
    manifest["agent_id"] = "runtime.test"
    manifest["model_binding"]["provider_id"] = "provider.openai"
    manifest["tools"] = []
    created = client.post("/v1/agents", json={"manifest": manifest})
    assert created.status_code == 201

    submitted = client.post(
        "/v1/agents/runtime.test/versions/1.0.0/jobs",
        headers={"Idempotency-Key": "openai-worker-integration"},
        json={"input": {"prompt": "hello from durable worker"}, "max_output_tokens": 48},
    )
    assert submitted.status_code == 202

    state = client.app.state
    worker = ExecutionJobWorker(
        state.execution_jobs, state.registry, state.executions,
        worker_id="openai-test-worker", lease_seconds=6, poll_interval_seconds=0.05,
    )
    assert worker.run_once() is True

    job = client.get(f"/v1/execution-jobs/{submitted.json()['job_id']}").json()
    assert job["state"] == "succeeded"
    execution = job["result"]["execution"]
    assert execution["provider_id"] == "provider.openai"
    assert execution["output"] == "worker provider result"
    assert execution["usage"]["input_tokens"] == 11
    assert execution["usage"]["output_tokens"] == 4
    assert execution["usage"]["cost_usd"] is None

def test_worker_waits_for_heartbeat_thread_before_returning(client):
    create_agent(client)
    submitted = submit(client, "worker-heartbeat-shutdown")
    worker = make_worker(client)
    heartbeat_started = Event()
    release_heartbeat = Event()

    def blocked_heartbeat(_lease, _stop, _cancel_requested, _lease_lost):
        heartbeat_started.set()
        release_heartbeat.wait(timeout=5)

    worker._maintain_lease = blocked_heartbeat
    with ThreadPoolExecutor(max_workers=1) as executor:
        result = executor.submit(worker.run_once)
        assert heartbeat_started.wait(timeout=2)
        assert result.done() is False
        release_heartbeat.set()
        assert result.result(timeout=3) is True

    job = client.get(f"/v1/execution-jobs/{submitted.json()['job_id']}").json()
    assert job["state"] == "succeeded"




def capability_contract(timeout_seconds=8):
    return {
        "schema_version": "1.0.0",
        "capability_id": "crm.contact.read",
        "version": "1.0.0",
        "name": "Read contact",
        "description": "Read one tenant-owned contact.",
        "input_schema": {
            "type": "object",
            "properties": {"contact_id": {"type": "string", "minLength": 1}},
            "required": ["contact_id"],
            "additionalProperties": False,
        },
        "output_schema": {
            "type": "object",
            "properties": {"name": {"type": "string"}},
            "required": ["name"],
            "additionalProperties": False,
        },
        "auth_ref": "policy:crm.contact.read",
        "permission_profile": {"principal_scope": "user", "actions": ["crm.contact.read"]},
        "timeout_seconds": timeout_seconds,
        "audit": {
            "required": True,
            "events": ["requested", "authorized", "completed", "failed"],
            "record_input": False,
            "record_output": False,
        },
    }


def enqueue_capability(client, key="capability-worker-job", timeout_seconds=8):
    state = client.app.state
    artifact, _ = state.capabilities.register(capability_contract(timeout_seconds), "test-tenant")
    job, _ = state.execution_jobs.create(
        tenant_id="test-tenant",
        subject_id="test-user",
        principal_type="user",
        workload_kind="provider_invocation",
        handler_id="provider.fake",
        handler_version="1.0.0",
        workload_ref="capability:crm.contact.read@1.0.0",
        workload_hash=artifact.content_hash,
        payload={
            "capability_id": "crm.contact.read",
            "version": "1.0.0",
            "input": {"contact_id": "contact-123"},
        },
        idempotency_key=key,
    )
    return job


def capability_test_read_contact(context, value):
    context.raise_if_expired()
    if context.tenant_id != "test-tenant" or context.subject_id != "test-user":
        raise ValueError("unexpected invocation identity")
    if context.timeout_seconds != 8 or value != {"contact_id": "contact-123"}:
        raise ValueError("unexpected invocation contract")
    return {"name": "Ada"}


def capability_test_invalid_output(_context, _value):
    return {"name": 42}


def capability_test_slow_handler(context, _value):
    time.sleep(context.timeout_seconds + 2)
    return {"name": "Too late"}


def capability_test_non_json_output(_context, _value):
    return object()


class CapabilityTestSecretBroker:
    def resolve(self, request):
        if (
            request.tenant_id != "test-tenant"
            or request.subject_id != "test-user"
            or request.capability_id != "crm.contact.read"
            or request.capability_version != "1.0.0"
            or request.secret_ref != "secret://crm/contact-reader"
            or request.purpose != "crm.api.read"
            or len(request.contract_hash) != 64
        ):
            raise PermissionError("secret scope mismatch")
        return "short-lived-test-secret"


def capability_test_secret_handler(context, _value):
    secret = context.resolve_secret("secret://crm/contact-reader", "crm.api.read")
    return {"name": "authorized" if secret == "short-lived-test-secret" else "denied"}


def test_worker_executes_capability_through_static_handler_and_validates_output(client):
    job = enqueue_capability(client)
    worker = make_worker(
        client,
        capability_handlers={("provider.fake", "1.0.0"): capability_test_read_contact},
    )
    assert worker.run_once() is True
    completed = client.app.state.execution_jobs.get(job["job_id"], "test-tenant")
    assert completed["state"] == "succeeded"
    assert completed["result"] == {
        "capability_id": "crm.contact.read",
        "version": "1.0.0",
        "output": {"name": "Ada"},
    }


def test_capability_secret_broker_receives_exact_invocation_scope(client):
    job = enqueue_capability(client, "capability-secret-scope")
    worker = make_worker(
        client,
        capability_handlers={( "provider.fake", "1.0.0"): capability_test_secret_handler},
        secret_broker=CapabilityTestSecretBroker(),
    )
    assert worker.run_once() is True
    completed = client.app.state.execution_jobs.get(job["job_id"], "test-tenant")
    assert completed["state"] == "succeeded"
    assert completed["result"]["output"] == {"name": "authorized"}


def test_capability_secret_resolution_fails_closed_without_broker():
    context = CapabilityInvocationContext(
        tenant_id="tenant-a",
        subject_id="user-a",
        capability_id="crm.contact.read",
        version="1.0.0",
        content_hash="a" * 64,
        timeout_seconds=5,
        deadline_monotonic=time.monotonic() + 5,
    )
    with pytest.raises(PermissionError, match="not configured"):
        context.resolve_secret("secret://crm/contact-reader", "crm.api.read")
    with pytest.raises(ValueError, match="opaque"):
        context.resolve_secret("not-a-secret-ref", "crm.api.read")


def test_worker_fails_capability_job_when_handler_result_is_not_json(client):
    job = enqueue_capability(client, "capability-non-json-output")
    worker = make_worker(
        client,
        capability_handlers={( "provider.fake", "1.0.0"): capability_test_non_json_output},
    )
    assert worker.run_once() is True
    failed = client.app.state.execution_jobs.get(job["job_id"], "test-tenant")
    assert failed["state"] == "failed"
    assert failed["error_code"] == "provider_execution_failed"


def test_worker_fails_capability_job_without_static_handler(client):
    job = enqueue_capability(client, "capability-no-handler")
    assert make_worker(client).run_once() is True
    failed = client.app.state.execution_jobs.get(job["job_id"], "test-tenant")
    assert failed["state"] == "failed"
    assert failed["error_code"] == "provider_execution_failed"


def test_worker_fails_capability_job_when_handler_output_violates_contract(client):
    job = enqueue_capability(client, "capability-invalid-output")
    worker = make_worker(
        client,
        capability_handlers={("provider.fake", "1.0.0"): capability_test_invalid_output},
    )
    assert worker.run_once() is True
    failed = client.app.state.execution_jobs.get(job["job_id"], "test-tenant")
    assert failed["state"] == "failed"
    assert failed["error_code"] == "provider_execution_failed"



def test_capability_invocation_context_exposes_cooperative_deadline(monkeypatch):
    now = [100.0]
    monkeypatch.setattr("app.worker.time.monotonic", lambda: now[0])
    context = CapabilityInvocationContext(
        tenant_id="tenant-a",
        subject_id="user-a",
        capability_id="crm.contact.read",
        version="1.0.0",
        content_hash="a" * 64,
        timeout_seconds=5,
        deadline_monotonic=105.0,
    )
    assert context.remaining_seconds() == 5.0
    context.raise_if_expired()
    now[0] = 104.5
    assert context.remaining_seconds() == 0.5
    context.raise_if_expired()
    now[0] = 105.0
    assert context.remaining_seconds() == 0.0
    with pytest.raises(TimeoutError, match="deadline exceeded"):
        context.raise_if_expired()


def test_worker_terminates_capability_handler_at_hard_deadline(client):
    job = enqueue_capability(client, "capability-hard-timeout", timeout_seconds=3)
    worker = make_worker(
        client,
        capability_handlers={("provider.fake", "1.0.0"): capability_test_slow_handler},
    )
    started = time.monotonic()
    assert worker.run_once() is True
    elapsed = time.monotonic() - started
    failed = client.app.state.execution_jobs.get(job["job_id"], "test-tenant")
    assert failed["state"] == "failed"
    assert failed["error_code"] == "provider_execution_failed"
    assert elapsed < 5

def test_isolated_capability_handler_stops_when_cancellation_is_requested():
    context = CapabilityInvocationContext(
        tenant_id="tenant-a",
        subject_id="user-a",
        capability_id="crm.contact.read",
        version="1.0.0",
        content_hash="a" * 64,
        timeout_seconds=8,
        deadline_monotonic=time.monotonic() + 8,
    )
    cancellation = Event()
    timer = Timer(0.5, cancellation.set)
    started = time.monotonic()
    timer.start()
    try:
        with pytest.raises(RuntimeError, match="capability execution cancelled"):
            _run_capability_handler_isolated(
                capability_test_slow_handler, context, {}, cancellation
            )
    finally:
        timer.cancel()
        timer.join()
    assert time.monotonic() - started < 5
    assert cancellation.is_set()



def enqueue_admitted_agent_capability(client, key="admitted-agent-capability", approve=True):
    state = client.app.state
    root = Path(__file__).resolve().parents[2]
    manifest = json.loads((root / "examples" / "agent-manifest-v1.json").read_text())
    manifest["agent_id"] = "runtime.admitted"
    manifest["model_binding"]["provider_id"] = "provider.fake"
    manifest["tools"] = []
    manifest["tags"] = ["capability:crm.contact.read"]
    created = client.post("/v1/agents", json={"manifest": manifest})
    assert created.status_code == 201, created.text
    capability, _ = state.capabilities.register(capability_contract(), "test-tenant")
    state.capability_lifecycle.transition(
        "test-tenant", capability.capability_id, capability.version, "active", "operator", "approved"
    )
    proposal, _ = state.agent_capability_admissions.propose(
        "test-tenant", "runtime.admitted", "1.0.0",
        capability.capability_id, capability.version, "requester",
    )
    if approve:
        state.agent_capability_admissions.approve(proposal["admission_id"], "test-tenant", "approver")
    agent = state.registry.get("runtime.admitted", "1.0.0", "test-tenant")
    admission = {
        "admission_id": proposal["admission_id"], "agent_hash": agent.content_hash,
        "capability_hash": capability.content_hash, "workload_kind": "provider_invocation",
        "handler_id": "provider.fake", "handler_version": "1.0.0",
    }
    job, _ = state.execution_jobs.create(
        tenant_id="test-tenant", subject_id="test-user", principal_type="user",
        workload_kind=admission["workload_kind"], handler_id=admission["handler_id"],
        handler_version=admission["handler_version"],
        workload_ref="runtime.admitted@1.0.0", workload_hash=admission["agent_hash"],
        payload={
            "execution_kind": "capability_invocation", "admission_id": admission["admission_id"],
            "agent_id": "runtime.admitted", "agent_version": "1.0.0",
            "agent_hash": admission["agent_hash"],
            "capability_id": capability.capability_id, "capability_version": capability.version,
            "capability_hash": admission["capability_hash"],
            "input": {"contact_id": "contact-123"},
        },
        idempotency_key=key,
    )
    return job, proposal["admission_id"]


def test_worker_executes_admitted_agent_capability_with_live_approval(client):
    job, _ = enqueue_admitted_agent_capability(client)
    worker = make_worker(
        client, capability_handlers={("provider.fake", "1.0.0"): capability_test_read_contact}
    )
    assert worker.run_once() is True
    completed = client.app.state.execution_jobs.get(job["job_id"], "test-tenant")
    assert completed["state"] == "succeeded"
    assert completed["result"]["output"] == {"name": "Ada"}


def test_worker_rejects_revoked_agent_capability_before_handler_dispatch(client):
    job, admission_id = enqueue_admitted_agent_capability(client, "revoked-agent-capability")
    client.app.state.agent_capability_admissions.revoke(
        admission_id, "test-tenant", "security", "scope withdrawn"
    )
    worker = make_worker(
        client, capability_handlers={("provider.fake", "1.0.0"): capability_test_read_contact}
    )
    assert worker.run_once() is True
    failed = client.app.state.execution_jobs.get(job["job_id"], "test-tenant")
    assert failed["state"] == "failed"
    assert failed["error_code"] == "provider_execution_failed"


def test_worker_rejects_admitted_job_when_admission_provenance_is_tampered(client):
    job, _ = enqueue_admitted_agent_capability(client, "tampered-agent-capability")
    payload = dict(job["payload"])
    payload["admission_id"] = "forged-admission"
    with client.app.state.execution_jobs._connect() as connection:
        connection.execute(
            "UPDATE execution_jobs SET payload_json=? WHERE job_id=?",
            (json.dumps(payload, sort_keys=True, separators=(",", ":")), job["job_id"]),
        )
    worker = make_worker(
        client, capability_handlers={("provider.fake", "1.0.0"): capability_test_read_contact}
    )
    assert worker.run_once() is True
    failed = client.app.state.execution_jobs.get(job["job_id"], "test-tenant")
    assert failed["state"] == "failed"


def test_worker_rejects_pending_agent_capability_admission(client):
    job, _ = enqueue_admitted_agent_capability(client, "pending-agent-capability", approve=False)
    worker = make_worker(
        client, capability_handlers={("provider.fake", "1.0.0"): capability_test_read_contact}
    )
    assert worker.run_once() is True
    failed = client.app.state.execution_jobs.get(job["job_id"], "test-tenant")
    assert failed["state"] == "failed"


def test_worker_rejects_changed_agent_hash_in_admitted_payload(client):
    job, _ = enqueue_admitted_agent_capability(client, "changed-agent-hash")
    payload = dict(job["payload"])
    payload["agent_hash"] = "f" * 64
    with client.app.state.execution_jobs._connect() as connection:
        connection.execute(
            "UPDATE execution_jobs SET payload_json=? WHERE job_id=?",
            (json.dumps(payload, sort_keys=True, separators=(",", ":")), job["job_id"]),
        )
    worker = make_worker(
        client, capability_handlers={("provider.fake", "1.0.0"): capability_test_read_contact}
    )
    assert worker.run_once() is True
    failed = client.app.state.execution_jobs.get(job["job_id"], "test-tenant")
    assert failed["state"] == "failed"


@pytest.mark.parametrize(
    ("field", "value", "storage"),
    [
        ("admission_id", "forged-admission", "payload"),
        ("agent_id", "other.agent", "payload"),
        ("agent_version", "2.0.0", "payload"),
        ("agent_hash", "f" * 64, "payload"),
        ("capability_id", "crm.contact.write", "payload"),
        ("capability_version", "2.0.0", "payload"),
        ("capability_hash", "f" * 64, "payload"),
        ("workload_hash", "f" * 64, "job"),
        ("handler_id", "provider.other", "job"),
        ("handler_version", "2.0.0", "job"),
    ],
)
def test_worker_rejects_each_tampered_admission_binding(client, field, value, storage):
    job, _ = enqueue_admitted_agent_capability(client, f"tampered-binding-{field}")
    if storage == "payload":
        payload = dict(job["payload"])
        payload[field] = value
        with client.app.state.execution_jobs._connect() as connection:
            connection.execute(
                "UPDATE execution_jobs SET payload_json=? WHERE job_id=?",
                (json.dumps(payload, sort_keys=True, separators=(",", ":")), job["job_id"]),
            )
    else:
        # Column names are selected only from the fixed parameter set above.
        with client.app.state.execution_jobs._connect() as connection:
            connection.execute(
                f"UPDATE execution_jobs SET {field}=? WHERE job_id=?",
                (value, job["job_id"]),
            )

    worker = make_worker(
        client,
        capability_handlers={("provider.fake", "1.0.0"): capability_test_read_contact},
    )
    assert worker.run_once() is True
    failed = client.app.state.execution_jobs.get(job["job_id"], "test-tenant")
    assert failed["state"] == "failed"
    assert failed["error_code"] == "provider_execution_failed"




def test_durable_cancellation_wins_completion_race(client):
    job = enqueue_capability(client, "worker-cancel-completion-race")
    service = client.app.state.execution_jobs
    claim = service.claim("race-worker", lease_seconds=10)
    assert claim is not None and claim["job_id"] == job["job_id"]
    service.start(job["job_id"], "test-tenant", "race-worker", claim["lease_token"])
    requested = service.request_cancel(
        job["job_id"], "test-tenant", "test-operator"
    )
    assert requested["state"] == "cancel_requested"

    completed = service.complete(
        job["job_id"], "test-tenant", "race-worker", claim["lease_token"],
        {"output": {"name": "must-not-be-published"}},
    )

    assert completed["state"] == "cancelled"
    assert completed["result"] is None
    events = service.list_events(job["job_id"], "test-tenant")
    assert [event["to_state"] for event in events][-2:] == [
        "cancel_requested", "cancelled"
    ]
    assert events[-1]["reason_code"] == "cancellation_won_completion_race"


def test_worker_confirms_durable_cancellation_after_terminating_handler(client):
    job = enqueue_capability(client, "worker-durable-cancellation", timeout_seconds=8)
    worker = make_worker(
        client,
        capability_handlers={("provider.fake", "1.0.0"): capability_test_slow_handler},
        lease_seconds=3,
    )
    worker_thread = Thread(target=worker.run_once)
    worker_thread.start()
    deadline = time.monotonic() + 4
    while time.monotonic() < deadline:
        current = client.app.state.execution_jobs.get(job["job_id"], "test-tenant")
        if current["state"] == "running":
            break
        time.sleep(0.02)
    else:
        pytest.fail("worker did not start the durable job")

    requested = client.app.state.execution_jobs.request_cancel(
        job["job_id"], "test-tenant", "test-operator"
    )
    assert requested["state"] == "cancel_requested"
    worker_thread.join(timeout=5)
    assert not worker_thread.is_alive()

    cancelled = client.app.state.execution_jobs.get(job["job_id"], "test-tenant")
    assert cancelled["state"] == "cancelled"
    events = client.app.state.execution_jobs.list_events(job["job_id"], "test-tenant")
    assert [event["to_state"] for event in events][-2:] == [
        "cancel_requested", "cancelled"
    ]



def test_queued_cancellation_is_terminal_without_waiting_for_worker(client):
    job = enqueue_capability(client, "queued-cancellation-terminal")
    service = client.app.state.execution_jobs

    cancelled = service.request_cancel(
        job["job_id"], "test-tenant", "test-operator"
    )

    assert cancelled["state"] == "cancelled"
    assert cancelled["completed_at"] is not None
    assert cancelled["result"] is None
    assert service.claim("after-queued-cancel", lease_seconds=5) is None
    events = service.list_events(job["job_id"], "test-tenant")
    assert [event["to_state"] for event in events] == ["queued", "cancelled"]
    assert events[-1]["reason_code"] == "cancellation_confirmed_before_claim"


@pytest.mark.parametrize("start_worker", [False, True])
def test_expired_worker_lease_finalizes_pending_cancellation(client, start_worker):
    job = enqueue_capability(client, f"expired-cancel-lease-{start_worker}")
    service = client.app.state.execution_jobs
    claim = service.claim("lost-cancel-worker", lease_seconds=10)
    assert claim is not None and claim["job_id"] == job["job_id"]
    if start_worker:
        service.start(job["job_id"], "test-tenant", "lost-cancel-worker", claim["lease_token"])
    requested = service.request_cancel(
        job["job_id"], "test-tenant", "test-operator"
    )
    assert requested["state"] == "cancel_requested"

    with service._connect() as connection:
        connection.execute(
            "UPDATE execution_jobs SET lease_expires_at=? WHERE job_id=?",
            ("2000-01-01T00:00:00+00:00", job["job_id"]),
        )

    recovered = service.recover_expired_leases()
    assert recovered["cancelled_after_cancel_request"] == 1
    assert recovered["failed_ambiguous_running"] == 0
    cancelled = service.get(job["job_id"], "test-tenant")
    assert cancelled["state"] == "cancelled"
    assert cancelled["result"] is None

    with pytest.raises(JobLeaseError):
        service.complete(
            job["job_id"], "test-tenant", "lost-cancel-worker", claim["lease_token"],
            {"output": {"name": "must-not-be-published"}},
        )
    with pytest.raises(JobLeaseError):
        service.fail(
            job["job_id"], "test-tenant", "lost-cancel-worker", claim["lease_token"],
            "late_worker_failure",
        )

    events = service.list_events(job["job_id"], "test-tenant")
    assert [event["to_state"] for event in events][-2:] == [
        "cancel_requested", "cancelled"
    ]
    assert events[-1]["reason_code"] == "cancellation_confirmed_after_lease_expiry"
    assert service.recover_expired_leases()["cancelled_after_cancel_request"] == 0



def test_durable_cancellation_wins_worker_failure_race(client):
    job = enqueue_capability(client, "worker-cancel-failure-race")
    service = client.app.state.execution_jobs
    claim = service.claim("failure-race-worker", lease_seconds=10)
    assert claim is not None and claim["job_id"] == job["job_id"]
    service.start(job["job_id"], "test-tenant", "failure-race-worker", claim["lease_token"])
    service.request_cancel(job["job_id"], "test-tenant", "test-operator")

    failed = service.fail(
        job["job_id"], "test-tenant", "failure-race-worker", claim["lease_token"],
        "provider_execution_failed",
    )

    assert failed["state"] == "cancelled"
    assert failed["error_code"] is None
    assert failed["result"] is None
    events = service.list_events(job["job_id"], "test-tenant")
    assert [event["to_state"] for event in events][-2:] == [
        "cancel_requested", "cancelled"
    ]
    assert events[-1]["reason_code"] == "cancellation_won_failure_race"



def test_expired_running_job_without_cancellation_remains_ambiguous_failure(client):
    job = enqueue_capability(client, "expired-running-ambiguous")
    service = client.app.state.execution_jobs
    claim = service.claim("ambiguous-worker", lease_seconds=10)
    assert claim is not None
    service.start(job["job_id"], "test-tenant", "ambiguous-worker", claim["lease_token"])
    with service._connect() as connection:
        connection.execute(
            "UPDATE execution_jobs SET lease_expires_at=? WHERE job_id=?",
            ("2000-01-01T00:00:00+00:00", job["job_id"]),
        )

    recovered = service.recover_expired_leases()
    assert recovered["failed_ambiguous_running"] == 1
    assert recovered["cancelled_after_cancel_request"] == 0
    failed = service.get(job["job_id"], "test-tenant")
    assert failed["state"] == "failed"
    assert failed["error_code"] == "worker_lost_ambiguous_outcome"
    assert service.claim("retry-ambiguous", lease_seconds=5) is None


def test_expired_lease_before_start_is_requeued_when_not_cancelled(client):
    job = enqueue_capability(client, "expired-leased-requeue")
    service = client.app.state.execution_jobs
    claim = service.claim("unstarted-worker", lease_seconds=10)
    assert claim is not None
    with service._connect() as connection:
        connection.execute(
            "UPDATE execution_jobs SET lease_expires_at=? WHERE job_id=?",
            ("2000-01-01T00:00:00+00:00", job["job_id"]),
        )

    recovered = service.recover_expired_leases()
    assert recovered["requeued_leased"] == 1
    queued = service.get(job["job_id"], "test-tenant")
    assert queued["state"] == "queued"
    assert queued["attempt"] == 0
    assert service.claim("replacement-worker", lease_seconds=5) is not None


def test_queued_cancellation_request_is_idempotent(client):
    job = enqueue_capability(client, "queued-cancellation-idempotent")
    service = client.app.state.execution_jobs
    first = service.request_cancel(job["job_id"], "test-tenant", "operator-one")
    second = service.request_cancel(job["job_id"], "test-tenant", "operator-two")

    assert first["state"] == second["state"] == "cancelled"
    events = service.list_events(job["job_id"], "test-tenant")
    assert [event["to_state"] for event in events] == ["queued", "cancelled"]
    assert events[-1]["actor_id"] == "operator-one"



def test_running_cancellation_is_idempotent_and_preserves_first_actor(client):
    job = enqueue_capability(client, "running-cancel-idempotent")
    service = client.app.state.execution_jobs
    claim = service.claim("cancel-owner", lease_seconds=10)
    assert claim is not None
    service.start(job["job_id"], "test-tenant", "cancel-owner", claim["lease_token"])

    first = service.request_cancel(job["job_id"], "test-tenant", "first-operator")
    second = service.request_cancel(job["job_id"], "test-tenant", "second-operator")

    assert first["state"] == second["state"] == "cancel_requested"
    assert first["cancel_requested_at"] == second["cancel_requested_at"]
    events = service.list_events(job["job_id"], "test-tenant")
    assert [event["to_state"] for event in events] == [
        "queued", "leased", "running", "cancel_requested"
    ]
    assert events[-1]["actor_id"] == "first-operator"


def test_cancellation_request_does_not_disclose_foreign_tenant_job(client):
    job = enqueue_capability(client, "foreign-tenant-cancel")
    service = client.app.state.execution_jobs

    with pytest.raises(JobNotFoundError):
        service.request_cancel(job["job_id"], "another-tenant", "other-operator")

    assert service.get(job["job_id"], "test-tenant")["state"] == "queued"
    assert len(service.list_events(job["job_id"], "test-tenant")) == 1


def test_only_current_lease_owner_can_confirm_running_cancellation(client):
    job = enqueue_capability(client, "cancel-confirm-owner")
    service = client.app.state.execution_jobs
    claim = service.claim("actual-owner", lease_seconds=10)
    assert claim is not None
    service.start(job["job_id"], "test-tenant", "actual-owner", claim["lease_token"])
    service.request_cancel(job["job_id"], "test-tenant", "operator")

    with pytest.raises(JobLeaseError, match="lease owner"):
        service.confirm_cancel(
            job["job_id"], "test-tenant", "untrusted-supervisor",
            worker_id="different-worker", lease_token=claim["lease_token"],
        )

    assert service.get(job["job_id"], "test-tenant")["state"] == "cancel_requested"


def test_lease_owner_confirmation_clears_worker_fencing_fields(client):
    job = enqueue_capability(client, "cancel-confirm-clears-lease")
    service = client.app.state.execution_jobs
    claim = service.claim("confirming-owner", lease_seconds=10)
    assert claim is not None
    service.start(job["job_id"], "test-tenant", "confirming-owner", claim["lease_token"])
    service.request_cancel(job["job_id"], "test-tenant", "operator")

    cancelled = service.confirm_cancel(
        job["job_id"], "test-tenant", "confirming-owner",
        worker_id="confirming-owner", lease_token=claim["lease_token"],
    )

    assert cancelled["state"] == "cancelled"
    with service._connect() as connection:
        row = connection.execute(
            "SELECT worker_id, lease_token, lease_expires_at, result_json "
            "FROM execution_jobs WHERE job_id=?",
            (job["job_id"],),
        ).fetchone()
    assert tuple(row) == (None, None, None, None)
    events = service.list_events(job["job_id"], "test-tenant")
    assert events[-1]["reason_code"] == "termination_confirmed"


def test_terminal_success_cannot_be_rewritten_by_late_cancellation(client):
    job = enqueue_capability(client, "late-cancel-after-success")
    service = client.app.state.execution_jobs
    claim = service.claim("successful-worker", lease_seconds=10)
    assert claim is not None
    service.start(job["job_id"], "test-tenant", "successful-worker", claim["lease_token"])
    succeeded = service.complete(
        job["job_id"], "test-tenant", "successful-worker", claim["lease_token"],
        {"output": {"name": "completed"}},
    )
    events_before = service.list_events(job["job_id"], "test-tenant")

    late_cancel = service.request_cancel(job["job_id"], "test-tenant", "late-operator")

    assert succeeded["state"] == late_cancel["state"] == "succeeded"
    assert late_cancel["result"] == {"output": {"name": "completed"}}
    assert service.list_events(job["job_id"], "test-tenant") == events_before


def test_execution_job_event_ledger_rejects_update_and_delete(client):
    job = enqueue_capability(client, "append-only-job-ledger")
    service = client.app.state.execution_jobs
    event = service.list_events(job["job_id"], "test-tenant")[0]

    with service._connect() as connection:
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            connection.execute(
                "UPDATE execution_job_events SET reason_code=? WHERE event_id=?",
                ("rewritten", event["event_id"]),
            )
    with service._connect() as connection:
        with pytest.raises(Exception, match="append-only"):
            connection.execute(
                "DELETE FROM execution_job_events WHERE event_id=?",
                (event["event_id"],),
            )
    assert service.list_events(job["job_id"], "test-tenant")[0]["reason_code"] == "job_admitted"


def _create_same_capability_job(service, *, subject_id="test-user", principal_type="user"):
    return service.create(
        tenant_id="test-tenant",
        subject_id=subject_id,
        principal_type=principal_type,
        workload_kind="provider_invocation",
        handler_id="provider.fake",
        handler_version="1.0.0",
        workload_ref="capability:crm.contact.read@1.0.0",
        workload_hash=hashlib.sha256(b"same-workload").hexdigest(),
        payload={"capability_id": "crm.contact.read", "input": {"contact_id": "contact-123"}},
        idempotency_key="principal-bound-idempotency",
    )


def test_job_idempotency_replay_is_stable_for_same_principal(client):
    service = client.app.state.execution_jobs
    first, created = _create_same_capability_job(service)
    replay, replay_created = _create_same_capability_job(service)

    assert created is True
    assert replay_created is False
    assert replay["job_id"] == first["job_id"]
    assert replay["subject_id"] == first["subject_id"]


def test_job_idempotency_key_cannot_reveal_another_subjects_job(client):
    service = client.app.state.execution_jobs
    original, created = _create_same_capability_job(service)
    assert created is True

    with pytest.raises(JobConflictError, match="different job request"):
        _create_same_capability_job(service, subject_id="other-user")

    assert service.get(original["job_id"], "test-tenant")["subject_id"] == "test-user"


def test_job_idempotency_key_cannot_cross_principal_types(client):
    service = client.app.state.execution_jobs
    original, created = _create_same_capability_job(service)
    assert created is True

    with pytest.raises(JobConflictError, match="different job request"):
        _create_same_capability_job(service, principal_type="service")

    assert service.get(original["job_id"], "test-tenant")["principal_type"] == "user"


def _legacy_capability_request_hash():
    legacy_request = {
        "workload_kind": "provider_invocation",
        "handler_id": "provider.fake",
        "handler_version": "1.0.0",
        "workload_ref": "capability:crm.contact.read@1.0.0",
        "workload_hash": hashlib.sha256(b"same-workload").hexdigest(),
        "payload": {"capability_id": "crm.contact.read", "input": {"contact_id": "contact-123"}},
        "max_attempts": 1,
        "priority": 0,
    }
    canonical = json.dumps(legacy_request, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def test_legacy_idempotency_record_replays_for_its_original_principal(client):
    service = client.app.state.execution_jobs
    original, _ = _create_same_capability_job(service)
    with service._connect() as connection:
        connection.execute(
            "UPDATE execution_jobs SET request_hash=? WHERE job_id=?",
            (_legacy_capability_request_hash(), original["job_id"]),
        )

    replay, created = _create_same_capability_job(service)

    assert created is False
    assert replay["job_id"] == original["job_id"]


def test_legacy_idempotency_record_rejects_a_different_principal(client):
    service = client.app.state.execution_jobs
    original, _ = _create_same_capability_job(service)
    with service._connect() as connection:
        connection.execute(
            "UPDATE execution_jobs SET request_hash=? WHERE job_id=?",
            (_legacy_capability_request_hash(), original["job_id"]),
        )

    with pytest.raises(JobConflictError, match="different job request"):
        _create_same_capability_job(service, subject_id="other-user")
