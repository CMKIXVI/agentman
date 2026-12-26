from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from fastapi.testclient import TestClient

from app.main import create_app
from auth_helpers import configure_test_access

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = json.loads((ROOT / "examples" / "workflow-graph-v1.json").read_text(encoding="utf-8"))
RESPONSE_SCHEMA = json.loads((ROOT / "schemas" / "workflow-validation-response-v1.schema.json").read_text(encoding="utf-8"))
RESPONSE_VALIDATOR = Draft202012Validator(RESPONSE_SCHEMA)


def assert_validation_contract(payload: dict) -> None:
    RESPONSE_VALIDATOR.validate(payload)
    assert payload["valid"] is (len(payload["errors"]) == 0)


def client_for(tmp_path: Path) -> TestClient:
    return TestClient(configure_test_access(create_app(str(tmp_path / "validation.sqlite3"))))


def test_validate_accepts_canonical_workflow_without_persisting(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    response = client.post("/v1/workflows/validate", json={"definition": EXAMPLE})
    assert response.status_code == 200
    payload = response.json()
    assert_validation_contract(payload)
    assert payload == {"valid": True, "errors": []}
    assert client.app.state.workflow_artifacts.list("test-tenant") == []


@pytest.mark.parametrize(
    ("mutation", "expected_path"),
    [
        ({"workflow_id": "INVALID ID"}, "workflow_id"),
        ({"version": "latest"}, "version"),
        ({"name": ""}, "name"),
        ({"entry_node_id": "missing-node"}, "entry_node_id"),
        ({"nodes": []}, "nodes"),
        ({"nodes": [{"node_id": "n1", "type": "script", "name": "Unsafe"}]}, "nodes[0].type"),
        ({"nodes": [{"node_id": "n1", "type": "trigger", "name": "Start"}, {"node_id": "n1", "type": "tool", "name": "Dup", "capability_ref": "lead-enrichment@1.2.0", "input": {}}]}, "nodes[1].node_id"),
        ({"edges": [{"source_node_id": "missing", "target_node_id": "enrich-lead", "kind": "success"}]}, "edges[0].source_node_id"),
        ({"edges": [{"source_node_id": "trigger-manual", "target_node_id": "missing", "kind": "success"}]}, "edges[0].target_node_id"),
        ({"edges": [{"source_node_id": "trigger-manual", "target_node_id": "enrich-lead", "kind": "failure"}]}, "edges[0].kind"),
    ],
)
def test_validate_returns_contract_conforming_errors_for_invalid_graphs(
    tmp_path: Path, mutation: dict, expected_path: str
) -> None:
    definition = copy.deepcopy(EXAMPLE)
    definition.update(mutation)
    response = client_for(tmp_path).post("/v1/workflows/validate", json={"definition": definition})
    assert response.status_code == 200
    payload = response.json()
    assert_validation_contract(payload)
    assert payload["valid"] is False
    assert any(error["path"] == expected_path for error in payload["errors"])


def test_validate_does_not_claim_capability_is_active(tmp_path: Path) -> None:
    definition = copy.deepcopy(EXAMPLE)
    definition["nodes"][1]["capability_ref"] = "not-registered@9.9.9"
    client = client_for(tmp_path)
    response = client.post("/v1/workflows/validate", json={"definition": definition})
    assert response.status_code == 200
    assert_validation_contract(response.json())
    assert response.json()["valid"] is True
    registered = client.post("/v1/workflows", json={"definition": definition})
    assert registered.status_code == 422


def test_validation_requires_authentication(tmp_path: Path) -> None:
    app = create_app(str(tmp_path / "unauthenticated.sqlite3"))
    response = TestClient(app).post("/v1/workflows/validate", json={"definition": EXAMPLE})
    assert response.status_code in (401, 403)


def test_published_validation_response_examples_match_schema() -> None:
    success = json.loads((ROOT / "examples" / "workflow-validation-success-v1.json").read_text(encoding="utf-8"))
    failure = json.loads((ROOT / "examples" / "workflow-validation-failure-v1.json").read_text(encoding="utf-8"))
    RESPONSE_VALIDATOR.validate(success)
    RESPONSE_VALIDATOR.validate(failure)



@pytest.mark.parametrize(
    "policy_change",
    [
        {"capability_id": "workflow.other"},
        {"actions": ["workflow.register"]},
        {"principal_ids": ["another-user"]},
        {"tenant_ids": ["another-tenant"]},
        {"resource_ids": ["another-workflow"]},
        {"active": False},
        {"effect": "permit"},
        {"expires_at": "2020-01-01T00:00:00+00:00"},
        {"not_before": "2030-01-01T00:00:00+00:00"},
        {"expires_at": "not-a-timestamp"},
    ],
)
def test_validation_denies_non_matching_or_invalid_grants(
    tmp_path: Path, policy_change: dict
) -> None:
    app = configure_test_access(create_app(str(tmp_path / "denied.sqlite3")))
    app.state.authorization_policies = [
        {**app.state.authorization_policies[-1], **policy_change}
    ]
    response = TestClient(app).post(
        "/v1/workflows/validate", json={"definition": EXAMPLE}
    )
    assert response.status_code == 403
    assert response.json()["detail"]["reason"] == "no_matching_allow_policy"


def test_explicit_deny_overrides_validation_allow(tmp_path: Path) -> None:
    app = configure_test_access(create_app(str(tmp_path / "explicit-deny.sqlite3")))
    allow = next(
        policy for policy in app.state.authorization_policies
        if policy["capability_id"] == "workflow.registry"
        and policy["actions"] == ["workflow.validate"]
    )
    app.state.authorization_policies.append(
        {**allow, "policy_id": "test.workflow.validate.deny", "effect": "deny"}
    )
    response = TestClient(app).post(
        "/v1/workflows/validate", json={"definition": EXAMPLE}
    )
    assert response.status_code == 403
    assert response.json()["detail"]["reason"] == "explicit_deny"


def test_validation_rejects_unexpected_request_envelope_fields(tmp_path: Path) -> None:
    response = client_for(tmp_path).post(
        "/v1/workflows/validate",
        json={"definition": EXAMPLE, "persist": True},
    )
    assert response.status_code == 422


def test_invalid_validation_does_not_create_artifact(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    definition = copy.deepcopy(EXAMPLE)
    definition["workflow_id"] = "INVALID ID"
    response = client.post(
        "/v1/workflows/validate", json={"definition": definition}
    )
    assert response.status_code == 200
    assert_validation_contract(response.json())
    assert response.json()["valid"] is False
    assert client.app.state.workflow_artifacts.list("test-tenant") == []



def test_validation_grant_is_scoped_to_the_requested_workflow_id(tmp_path: Path) -> None:
    app = configure_test_access(create_app(str(tmp_path / "resource-scope.sqlite3")))
    grant = next(
        policy for policy in app.state.authorization_policies
        if policy["capability_id"] == "workflow.registry"
        and policy["actions"] == ["workflow.validate"]
    )
    grant["resource_ids"] = ["lead-enrichment"]
    definition = copy.deepcopy(EXAMPLE)
    definition["workflow_id"] = "another-workflow"
    response = TestClient(app).post(
        "/v1/workflows/validate", json={"definition": definition}
    )
    assert response.status_code == 403
    assert response.json()["detail"]["reason"] == "no_matching_allow_policy"



def test_validation_denies_when_policy_set_is_empty(tmp_path: Path) -> None:
    app = configure_test_access(create_app(str(tmp_path / "no-grants.sqlite3")))
    app.state.authorization_policies = []
    response = TestClient(app).post(
        "/v1/workflows/validate", json={"definition": EXAMPLE}
    )
    assert response.status_code == 403
    assert response.json()["detail"]["reason"] == "no_matching_allow_policy"


def test_missing_workflow_id_uses_non_privileged_draft_resource(tmp_path: Path) -> None:
    app = configure_test_access(create_app(str(tmp_path / "draft-resource.sqlite3")))
    grant = next(
        policy for policy in app.state.authorization_policies
        if policy["capability_id"] == "workflow.registry"
        and policy["actions"] == ["workflow.validate"]
    )
    grant["resource_ids"] = ["lead-enrichment"]
    definition = copy.deepcopy(EXAMPLE)
    definition.pop("workflow_id")
    response = TestClient(app).post(
        "/v1/workflows/validate", json={"definition": definition}
    )
    assert response.status_code == 403
    assert response.json()["detail"]["reason"] == "no_matching_allow_policy"

@pytest.mark.parametrize(
    ("tenant_id", "tenant_status", "expected_reason"),
    [
        (None, None, "missing_tenant"),
        ("unprovisioned-tenant", None, "tenant_not_provisioned"),
        ("test-tenant", "suspended", "tenant_inactive"),
        ("test-tenant", "decommissioned", "tenant_inactive"),
    ],
)
def test_validation_requires_a_provisioned_active_tenant(
    tmp_path: Path,
    tenant_id: str | None,
    tenant_status: str | None,
    expected_reason: str,
) -> None:
    from app.authentication import require_authenticated_principal
    from app.principal import Principal

    app = configure_test_access(create_app(str(tmp_path / f"tenant-{expected_reason}.sqlite3")))
    if tenant_status is not None:
        app.state.tenants.transition("test-tenant", tenant_status, "test-bootstrap")
    app.dependency_overrides[require_authenticated_principal] = lambda: Principal(
        "test-user", "user", tenant_id
    )

    response = TestClient(app).post(
        "/v1/workflows/validate", json={"definition": EXAMPLE}
    )

    assert response.status_code == 403
    assert response.json()["detail"]["reason"] == expected_reason
