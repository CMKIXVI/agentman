import json
import sqlite3

import pytest

from app.agent_capability_admission import (
    AdmissionError,
    AdmissionNotFound,
    AgentCapabilityAdmission,
    _require_page,
)


def _service(tmp_path):
    service = AgentCapabilityAdmission(tmp_path / "admissions.db", None, None, None, {})
    with sqlite3.connect(service.database_path) as db:
        db.execute(
            """INSERT INTO agent_capability_admissions
            (admission_id,tenant_id,agent_id,agent_version,agent_hash,capability_id,
             capability_version,capability_hash,workload_kind,handler_id,handler_version,
             requested_by,approved_by,status,created_at,updated_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            ("adm-1", "tenant-a", "agent-a", "1", "agent-hash", "cap-a", "1",
             "cap-hash", "python", "handler-a", "1", "requester", "approver",
             "approved", "2026-01-01T00:00:00+00:00", "2026-01-01T00:00:00+00:00"),
        )
        for index in range(5):
            db.execute(
                """INSERT INTO agent_capability_admission_events
                VALUES(?,?,?,?,?,?,?)""",
                (f"event-{index}", "adm-1", "tenant-a", "actor", "approved",
                 json.dumps({"index": index}), f"2026-01-01T00:00:0{index}+00:00"),
            )
    return service


@pytest.mark.parametrize("limit", [0, -1, 201, True, 1.5, "10", None])
def test_page_limit_rejects_unbounded_or_non_integer_values(limit):
    with pytest.raises(AdmissionError):
        _require_page(limit, 0)


@pytest.mark.parametrize("offset", [-1, 100001, True, 1.5, "0", None])
def test_page_offset_rejects_invalid_values(offset):
    with pytest.raises(AdmissionError):
        _require_page(10, offset)


@pytest.mark.parametrize(("limit", "offset"), [(1, 0), (200, 100000), (100, 25)])
def test_page_accepts_documented_bounds(limit, offset):
    assert _require_page(limit, offset) == (limit, offset)


def test_list_page_is_tenant_scoped_and_bounded(tmp_path):
    service = _service(tmp_path)
    assert service.list_page("tenant-a", "agent-a", "1", limit=1) [0]["admission_id"] == "adm-1"
    assert service.list_page("tenant-b", "agent-a", "1") == []
    assert service.list_page("tenant-a", "agent-a", "1", offset=1) == []


def test_events_page_returns_stable_bounded_pages(tmp_path):
    service = _service(tmp_path)
    first = service.events_page("adm-1", "tenant-a", limit=2)
    second = service.events_page("adm-1", "tenant-a", limit=2, offset=2)
    assert [item["event_id"] for item in first] == ["event-0", "event-1"]
    assert [item["event_id"] for item in second] == ["event-2", "event-3"]
    assert service.events_page("adm-1", "tenant-a", limit=2, offset=20) == []


def test_events_page_does_not_disclose_other_tenants(tmp_path):
    service = _service(tmp_path)
    with pytest.raises(AdmissionNotFound):
        service.events_page("adm-1", "tenant-b")


def test_revoke_requires_the_admission_tenant(tmp_path):
    service = _service(tmp_path)
    with pytest.raises(AdmissionNotFound):
        service.revoke("adm-1", "tenant-b", "operator", "wrong tenant")
    assert service.list("tenant-a", "agent-a", "1")[0]["status"] == "approved"
    assert service.revoke("adm-1", "tenant-a", "operator", "policy change")["status"] == "revoked"
