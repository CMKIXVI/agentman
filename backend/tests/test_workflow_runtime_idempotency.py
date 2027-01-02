from datetime import UTC, datetime

import pytest

from app.workflow_artifact_registry import WorkflowArtifact
from app.workflow_runtime import DurableWorkflowRuntime, WorkflowRunConflict


def artifact():
    definition = {
        "workflow_id": "idempotency-check",
        "version": "1.0.0",
        "name": "Idempotency check",
        "entry_node_id": "start",
        "nodes": [{"node_id": "start", "type": "trigger", "name": "Start"}],
        "edges": [],
    }
    return WorkflowArtifact(
        tenant_id="tenant-a",
        workflow_id="idempotency-check",
        version="1.0.0",
        content_hash="a" * 64,
        definition=definition,
        dependency_pins=[],
        created_by="subject-a",
        created_at=datetime.now(UTC).isoformat(),
    )


def execute(runtime, *, tenant="tenant-a", company="company-a", subject="subject-a",
            key="intent-1", trigger_input=None):
    return runtime.execute(
        artifact(), tenant, company, subject, key,
        {"request": "run"} if trigger_input is None else trigger_input, {},
    )


def test_same_principal_replay_returns_original_run():
    runtime = DurableWorkflowRuntime(":memory:")
    try:
        first, created = execute(runtime)
        replay, replay_created = execute(runtime)
        assert created is True
        assert replay_created is False
        assert replay["run_id"] == first["run_id"]
        assert replay["subject_id"] == "subject-a"
    finally:
        runtime.close()


def test_cross_principal_reuse_of_same_key_conflicts():
    runtime = DurableWorkflowRuntime(":memory:")
    try:
        execute(runtime)
        with pytest.raises(WorkflowRunConflict, match="principal"):
            execute(runtime, subject="subject-b")
    finally:
        runtime.close()


def test_same_principal_reuse_with_different_input_conflicts():
    runtime = DurableWorkflowRuntime(":memory:")
    try:
        execute(runtime)
        with pytest.raises(WorkflowRunConflict, match="different input"):
            execute(runtime, trigger_input={"request": "different"})
    finally:
        runtime.close()


def test_same_key_is_scoped_to_company():
    runtime = DurableWorkflowRuntime(":memory:")
    try:
        first, created_first = execute(runtime)
        second, created_second = execute(runtime, company="company-b")
        assert created_first is True
        assert created_second is True
        assert first["run_id"] != second["run_id"]
    finally:
        runtime.close()


def test_same_key_is_scoped_to_tenant():
    runtime = DurableWorkflowRuntime(":memory:")
    try:
        first, created_first = execute(runtime)
        second, created_second = execute(runtime, tenant="tenant-b")
        assert created_first is True
        assert created_second is True
        assert first["run_id"] != second["run_id"]
    finally:
        runtime.close()


@pytest.mark.parametrize("subject", ["", " ", None, 7])
def test_invalid_subject_is_rejected_before_persistence(subject):
    runtime = DurableWorkflowRuntime(":memory:")
    try:
        with pytest.raises(ValueError, match="subject"):
            execute(runtime, subject=subject)
        assert runtime.list("tenant-a", "company-a") == []
    finally:
        runtime.close()


def test_idempotency_key_limit_is_enforced():
    runtime = DurableWorkflowRuntime(":memory:")
    try:
        with pytest.raises(ValueError, match="idempotency"):
            execute(runtime, key="x" * 129)
    finally:
        runtime.close()


def test_oversized_trigger_input_is_rejected_before_run_creation():
    runtime = DurableWorkflowRuntime(":memory:")
    try:
        with pytest.raises(ValueError, match="oversized"):
            execute(runtime, trigger_input={"payload": "x" * 262_145})
        assert runtime.list("tenant-a", "company-a") == []
    finally:
        runtime.close()


@pytest.mark.parametrize("field", ["tenant", "company", "subject"])
@pytest.mark.parametrize("value", ["", " ", " leading", "trailing ", "line\nfeed", "tab\tvalue", "nul\x00value", "del\x7fvalue", "c1\x85value", "x" * 257])
def test_scope_identity_rejects_noncanonical_values(field, value):
    runtime = DurableWorkflowRuntime(":memory:")
    try:
        kwargs = {"tenant": "tenant-a", "company": "company-a", "subject": "subject-a"}
        kwargs[field] = value
        with pytest.raises(ValueError, match=field):
            execute(runtime, **kwargs)
        assert runtime.list("tenant-a", "company-a") == []
    finally:
        runtime.close()


@pytest.mark.parametrize("key", ["", " ", " leading", "trailing ", "has space", "line\nfeed", "tab\tvalue", "slash/value", "back\\slash", "é", "x" * 129])
def test_idempotency_key_rejects_unsafe_header_values(key):
    runtime = DurableWorkflowRuntime(":memory:")
    try:
        with pytest.raises(ValueError, match="idempotency key"):
            execute(runtime, key=key)
        assert runtime.list("tenant-a", "company-a") == []
    finally:
        runtime.close()


def test_idempotency_key_accepts_supported_punctuation_and_exact_limit():
    runtime = DurableWorkflowRuntime(":memory:")
    try:
        _, created = execute(runtime, key="A" + "x" * 123 + "._:-")
        assert created is True
    finally:
        runtime.close()


@pytest.mark.parametrize(
    "name",
    [
        "",
        "capability:",
        "capability:demo",
        "capability:demo@",
        "capability:demo@1",
        "capability:demo@1.0",
        "capability:Demo@1.0.0",
        "capability:de@1.0.0",
        "capability:demo name@1.0.0",
        "capability:demo/path@1.0.0",
        "capability:demo@01.0.0",
        "capability:demo@1.00.0",
        "capability:demo@1.0.00",
        "capability:demo@1.0.0 ",
        " capability:demo@1.0.0",
        "capability:demo@1.0.0\n",
        "capability:demo@1.0.0\x00",
        "capability:demo@1.0.0/../../module",
        "module:demo@1.0.0",
        "capability:demo@latest",
    ],
)
def test_register_action_rejects_unpinned_or_unsafe_names(name):
    runtime = DurableWorkflowRuntime(":memory:")
    try:
        with pytest.raises(ValueError, match="pinned capability"):
            runtime.register_action(name, lambda _input, _context: {})
        assert runtime.actions == {}
    finally:
        runtime.close()


@pytest.mark.parametrize(
    "name",
    [
        "capability:demo@1.0.0",
        "capability:demo.tool@1.2.3",
        "capability:demo_tool@1.2.3-alpha.1",
        "capability:demo-tool@1.2.3+build.7",
    ],
)
def test_register_action_accepts_pinned_semver_capability_names(name):
    runtime = DurableWorkflowRuntime(":memory:")
    def handler(_input, _context):
        return {"ok": True}
    try:
        runtime.register_action(name, handler)
        assert runtime.actions[name] is handler
    finally:
        runtime.close()


def test_register_action_rejects_non_callable_handler():
    runtime = DurableWorkflowRuntime(":memory:")
    try:
        with pytest.raises(ValueError, match="handler"):
            runtime.register_action("capability:demo@1.0.0", None)
        assert runtime.actions == {}
    finally:
        runtime.close()


def test_register_action_rejects_duplicate_pinned_capability():
    runtime = DurableWorkflowRuntime(":memory:")
    def first(_input, _context):
        return {"revision": 1}

    def second(_input, _context):
        return {"revision": 2}
    try:
        runtime.register_action("capability:demo@1.0.0", first)
        with pytest.raises(ValueError, match="already registered"):
            runtime.register_action("capability:demo@1.0.0", second)
        assert runtime.actions["capability:demo@1.0.0"] is first
    finally:
        runtime.close()
