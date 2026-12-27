from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.principal import Principal
from app.authentication import require_authenticated_principal
from auth_helpers import configure_test_access


ROOT = Path(__file__).resolve().parents[2]


def _client(tmp_path: Path) -> TestClient:
    app = configure_test_access(create_app(str(tmp_path / "admission-api.sqlite3")))
    for action in ("admission.read", "admission.events.read"):
        app.state.authorization_policies.append({
            "schema_version": "1.0.0",
            "policy_id": f"test.admission.{action}",
            "version": "1.0.0",
            "active": True,
            "effect": "allow",
            "capability_id": "agent.capability",
            "principal_scope": "user",
            "principal_ids": ["test-user"],
            "tenant_ids": ["test-tenant"],
            "actions": [action],
            "resource_ids": ["runtime.test", "adm-missing"],
            "created_at": "2026-11-12T00:00:00+00:00",
        })
    return TestClient(app)


def _register_agent(client: TestClient) -> tuple[str, str]:
    manifest = json.loads((ROOT / "examples" / "agent-manifest-v1.json").read_text())
    manifest["agent_id"] = "runtime.test"
    response = client.post("/v1/agents", json={"manifest": manifest})
    assert response.status_code == 201
    return manifest["agent_id"], manifest["version"]


def test_admission_list_returns_bounded_empty_page(client_tmp_path: Path) -> None:
    client = _client(client_tmp_path)
    agent_id, version = _register_agent(client)
    response = client.get(
        f"/v1/agents/{agent_id}/versions/{version}/capability-admissions",
        params={"limit": 10, "offset": 0},
    )
    assert response.status_code == 200
    assert response.json() == {
        "items": [], "limit": 10, "offset": 0, "next_offset": None
    }


@pytest.mark.parametrize(
    ("limit", "offset"),
    [(0, 0), (201, 0), (1, -1), (1, 100001)],
)
def test_admission_list_rejects_out_of_range_pagination(
    client_tmp_path: Path, limit: int, offset: int
) -> None:
    client = _client(client_tmp_path)
    agent_id, version = _register_agent(client)
    response = client.get(
        f"/v1/agents/{agent_id}/versions/{version}/capability-admissions",
        params={"limit": limit, "offset": offset},
    )
    assert response.status_code == 422


def test_admission_list_requires_an_existing_tenant_agent_version(client_tmp_path: Path) -> None:
    client = _client(client_tmp_path)
    response = client.get(
        "/v1/agents/missing.agent/versions/1.0.0/capability-admissions"
    )
    assert response.status_code == 404


def test_admission_events_hide_missing_or_foreign_admissions(client_tmp_path: Path) -> None:
    client = _client(client_tmp_path)
    response = client.get(
        "/v1/agent-capability-admissions/adm-missing/events",
        params={"limit": 10, "offset": 0},
    )
    assert response.status_code == 404


def test_admission_events_reject_out_of_range_pagination(client_tmp_path: Path) -> None:
    client = _client(client_tmp_path)
    response = client.get(
        "/v1/agent-capability-admissions/adm-missing/events",
        params={"limit": 201, "offset": 0},
    )
    assert response.status_code == 422


def test_admission_collection_requires_authentication(client_tmp_path: Path) -> None:
    app = create_app(str(client_tmp_path / "unauthenticated.sqlite3"))
    response = TestClient(app).get(
        "/v1/agent-capability-admissions/adm-missing/events"
    )
    assert response.status_code in (401, 403)
