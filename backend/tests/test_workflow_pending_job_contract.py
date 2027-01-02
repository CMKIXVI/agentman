from uuid import uuid4

import pytest

from app.workflow_runtime import DurableWorkflowRuntime


def pending_job(**overrides):
    value = {
        "_agentman_pending_job": True,
        "execution_job_id": str(uuid4()),
        "execution_state": "queued",
    }
    value.update(overrides)
    return value


@pytest.mark.parametrize(
    "state",
    ["queued", "leased", "running", "cancel_requested", "succeeded", "failed", "cancelled", "timed_out"],
)
def test_pending_job_accepts_durable_job_states(state):
    assert DurableWorkflowRuntime._is_pending_job(pending_job(execution_state=state))


@pytest.mark.parametrize(
    "job_id",
    ["", "job-1", "../job", "00000000-0000-0000-0000-00000000000Z",
     "00000000000000000000000000000000", " 00000000-0000-0000-0000-000000000001"],
)
def test_pending_job_rejects_noncanonical_job_identifiers(job_id):
    assert not DurableWorkflowRuntime._is_pending_job(pending_job(execution_job_id=job_id))


@pytest.mark.parametrize("state", ["", "pending", "complete", "unknown", None, 0, 1, False, True, [], {}, {"state": "queued"}])
def test_pending_job_rejects_unknown_or_untyped_states(state):
    assert not DurableWorkflowRuntime._is_pending_job(pending_job(execution_state=state))


@pytest.mark.parametrize(
    "marker",
    [
        None,
        [],
        "job",
        {},
        {"_agentman_pending_job": False, "execution_job_id": str(uuid4()), "execution_state": "queued"},
        {"_agentman_pending_job": True, "execution_job_id": str(uuid4())},
        {"_agentman_pending_job": True, "execution_state": "queued"},
        {**pending_job(), "tenant_id": "attacker-controlled"},
        {**pending_job(), "handler": "module.function"},
    ],
)
def test_pending_job_rejects_malformed_or_extended_markers(marker):
    assert not DurableWorkflowRuntime._is_pending_job(marker)

@pytest.mark.parametrize(
    "state",
    ["queued", "leased", "running", "cancel_requested", "succeeded", "failed", "cancelled", "timed_out"],
)
def test_pending_job_reference_factory_emits_exact_runtime_contract(state):
    job_id = str(uuid4())
    marker = DurableWorkflowRuntime.pending_job_reference(job_id, state)

    assert marker == {
        "_agentman_pending_job": True,
        "execution_job_id": job_id,
        "execution_state": state,
    }
    assert DurableWorkflowRuntime._is_pending_job(marker)


@pytest.mark.parametrize(
    ("job_id", "state"),
    [
        ("not-a-uuid", "queued"),
        (str(uuid4()), "unknown"),
        (str(uuid4()), None),
        (str(uuid4()), ["queued"]),
    ],
)
def test_pending_job_reference_factory_rejects_invalid_service_data(job_id, state):
    with pytest.raises(ValueError, match="durable execution job reference"):
        DurableWorkflowRuntime.pending_job_reference(job_id, state)
