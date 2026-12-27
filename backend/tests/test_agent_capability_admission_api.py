from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.authentication import require_authenticated_principal
from app.main import create_app
from app.principal import Principal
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
            "resource_ids": ["runtime.test", "missing.agent", "adm-missing"],
            "created_at": "2026-11-12T00:00:00+00:00",
        })
    return TestClient(app)


def _register_agent(client: TestClient) -> tuple[str, str]:
    manifest = json.loads((ROOT / "examples" / "agent-manifest-v1.json").read_text())
    manifest["agent_id"] = "runtime.test"
    response = client.post("/v1/agents", json={"manifest": manifest})
    assert response.status_code == 201
    return manifest["agent_id"], manifest["version"]


def test_admission_list_returns_bounded_empty_page(tmp_path: Path) -> None:
    client = _client(tmp_path)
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
    tmp_path: Path, limit: int, offset: int
) -> None:
    client = _client(tmp_path)
    agent_id, version = _register_agent(client)
    response = client.get(
        f"/v1/agents/{agent_id}/versions/{version}/capability-admissions",
        params={"limit": limit, "offset": offset},
    )
    assert response.status_code == 422


def test_admission_list_requires_an_existing_tenant_agent_version(tmp_path: Path) -> None:
    client = _client(tmp_path)
    response = client.get(
        "/v1/agents/missing.agent/versions/1.0.0/capability-admissions"
    )
    assert response.status_code == 404


def test_admission_events_hide_missing_or_foreign_admissions(tmp_path: Path) -> None:
    client = _client(tmp_path)
    response = client.get(
        "/v1/agent-capability-admissions/adm-missing/events",
        params={"limit": 10, "offset": 0},
    )
    assert response.status_code == 404


def test_admission_events_reject_out_of_range_pagination(tmp_path: Path) -> None:
    client = _client(tmp_path)
    response = client.get(
        "/v1/agent-capability-admissions/adm-missing/events",
        params={"limit": 201, "offset": 0},
    )
    assert response.status_code == 422


def test_admission_collection_requires_authentication(tmp_path: Path) -> None:
    app = create_app(str(tmp_path / "unauthenticated.sqlite3"))
    response = TestClient(app).get(
        "/v1/agent-capability-admissions/adm-missing/events"
    )
    assert response.status_code in (401, 403)



def test_admission_events_do_not_disclose_another_tenants_record(tmp_path: Path) -> None:
    client = _client(tmp_path)
    app = client.app
    service = app.state.agent_capability_admissions
    with sqlite3.connect(service.database_path) as db:
        db.execute(
            """INSERT INTO agent_capability_admissions
            (admission_id,tenant_id,agent_id,agent_version,agent_hash,capability_id,
             capability_version,capability_hash,workload_kind,handler_id,handler_version,
             requested_by,approved_by,status,created_at,updated_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            ("adm-foreign", "test-tenant", "runtime.test", "1.0.0", "agent-hash",
             "cap.example", "1.0.0", "cap-hash", "python", "handler", "1.0.0",
             "requester", "approver", "approved", "2026-01-01T00:00:00+00:00",
             "2026-01-01T00:00:00+00:00"),
        )

    app.state.tenants.create("other-tenant", "Other Tenant", "test-bootstrap")
    app.state.tenants.transition("other-tenant", "active", "test-bootstrap")
    app.state.authorization_policies.append({
        "schema_version": "1.0.0",
        "policy_id": "test.other-tenant.admission-events",
        "version": "1.0.0",
        "active": True,
        "effect": "allow",
        "capability_id": "agent.capability",
        "principal_scope": "user",
        "principal_ids": ["test-user"],
        "tenant_ids": ["other-tenant"],
        "actions": ["admission.events.read"],
        "resource_ids": ["adm-foreign"],
        "created_at": "2026-11-12T00:00:00+00:00",
    })
    app.dependency_overrides[require_authenticated_principal] = lambda: Principal(
        "test-user", "user", "other-tenant"
    )

    response = client.get("/v1/agent-capability-admissions/adm-foreign/events")
    assert response.status_code == 404
    assert response.json()["detail"] == "admission was not found"


@pytest.mark.parametrize("raw_limit", ["not-a-number", "1.5", "true"])
def test_admission_events_reject_non_integer_query_values(
    tmp_path: Path, raw_limit: str
) -> None:
    client = _client(tmp_path)
    response = client.get(
        "/v1/agent-capability-admissions/adm-missing/events",
        params={"limit": raw_limit},
    )
    assert response.status_code == 422


def test_admission_list_requires_authorization_even_for_valid_agent(tmp_path: Path) -> None:
    client = _client(tmp_path)
    agent_id, version = _register_agent(client)
    client.app.state.authorization_policies = [
        policy for policy in client.app.state.authorization_policies
        if policy.get("actions") != ["admission.read"]
    ]
    response = client.get(
        f"/v1/agents/{agent_id}/versions/{version}/capability-admissions"
    )
    assert response.status_code == 403



def test_admission_list_pages_are_ordered_and_use_empty_page_termination(tmp_path: Path) -> None:
    client = _client(tmp_path)
    agent_id, version = _register_agent(client)
    service = client.app.state.agent_capability_admissions
    with sqlite3.connect(service.database_path) as db:
        for capability_id in ("cap.alpha", "cap.beta"):
            db.execute(
                """INSERT INTO agent_capability_admissions
                (admission_id,tenant_id,agent_id,agent_version,agent_hash,capability_id,
                 capability_version,capability_hash,workload_kind,handler_id,handler_version,
                 requested_by,approved_by,status,created_at,updated_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (f"adm-{capability_id}", "test-tenant", agent_id, version, "agent-hash",
                 capability_id, "1.0.0", "cap-hash", "python", "handler", "1.0.0",
                 "requester", "approver", "approved", "2026-01-01T00:00:00+00:00",
                 "2026-01-01T00:00:00+00:00"),
            )

    url = f"/v1/agents/{agent_id}/versions/{version}/capability-admissions"
    first = client.get(url, params={"limit": 1, "offset": 0})
    second = client.get(url, params={"limit": 1, "offset": 1})
    final = client.get(url, params={"limit": 1, "offset": 2})

    assert first.status_code == second.status_code == final.status_code == 200
    assert first.json()["items"][0]["capability_id"] == "cap.alpha"
    assert first.json()["next_offset"] == 1
    assert second.json()["items"][0]["capability_id"] == "cap.beta"
    assert second.json()["next_offset"] == 2
    assert final.json()["items"] == []
    assert final.json()["next_offset"] is None


@pytest.mark.parametrize(
    ("limit", "offset", "returned", "expected_next"),
    [
        (1, 0, 1, 1),
        (25, 75, 25, 100),
        (200, 99800, 200, 100000),
        (200, 100000, 200, None),
        (200, 100000, 199, None),
    ],
)
def test_admission_list_next_offset_never_exceeds_supported_range(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    limit: int, offset: int, returned: int, expected_next: int | None,
) -> None:
    client = _client(tmp_path)
    agent_id, version = _register_agent(client)
    calls: list[tuple[str, str, str, int, int]] = []

    def page(tenant_id: str, requested_agent: str, requested_version: str,
             page_limit: int = 100, page_offset: int = 0) -> list[dict[str, str]]:
        calls.append((tenant_id, requested_agent, requested_version, page_limit, page_offset))
        return [{"admission_id": str(index)} for index in range(returned)]

    monkeypatch.setattr(client.app.state.agent_capability_admissions, "list_page", page)
    response = client.get(
        f"/v1/agents/{agent_id}/versions/{version}/capability-admissions",
        params={"limit": limit, "offset": offset},
    )
    assert response.status_code == 200
    assert response.json()["next_offset"] == expected_next
    assert calls == [("test-tenant", agent_id, version, limit, offset)]


@pytest.mark.parametrize(
    ("limit", "offset", "returned", "expected_next"),
    [
        (1, 0, 1, 1),
        (25, 75, 25, 100),
        (200, 99800, 200, 100000),
        (200, 100000, 200, None),
        (200, 100000, 199, None),
    ],
)
def test_admission_event_next_offset_never_exceeds_supported_range(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    limit: int, offset: int, returned: int, expected_next: int | None,
) -> None:
    client = _client(tmp_path)
    calls: list[tuple[str, str, int, int]] = []

    def page(admission_id: str, tenant_id: str, page_limit: int = 100,
             page_offset: int = 0) -> list[dict[str, str]]:
        calls.append((admission_id, tenant_id, page_limit, page_offset))
        return [{"event_id": str(index)} for index in range(returned)]

    monkeypatch.setattr(client.app.state.agent_capability_admissions, "events_page", page)
    response = client.get(
        "/v1/agent-capability-admissions/adm-missing/events",
        params={"limit": limit, "offset": offset},
    )
    assert response.status_code == 200
    assert response.json()["next_offset"] == expected_next
    assert calls == [("adm-missing", "test-tenant", limit, offset)]
