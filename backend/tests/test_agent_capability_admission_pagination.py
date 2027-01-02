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

@pytest.mark.parametrize(
    ("tenant_id", "agent_id", "version"),
    [("", "agent-a", "1"), ("tenant-a", "", "1"), ("tenant-a", "agent-a", "")],
)
def test_list_page_rejects_missing_scope_identity(tmp_path, tenant_id, agent_id, version):
    service = _service(tmp_path)
    with pytest.raises(AdmissionError):
        service.list_page(tenant_id, agent_id, version)


@pytest.mark.parametrize(("limit", "offset"), [(1, 0), (200, 100000)])
def test_events_page_accepts_exact_documented_limits(tmp_path, limit, offset):
    service = _service(tmp_path)
    page = service.events_page("adm-1", "tenant-a", limit, offset)
    assert len(page) <= limit
    assert all("event_id" in item and "detail" in item for item in page)


def test_events_page_missing_and_foreign_admissions_have_same_error(tmp_path):
    service = _service(tmp_path)
    with pytest.raises(AdmissionNotFound, match="admission was not found"):
        service.events_page("missing", "tenant-a")
    with pytest.raises(AdmissionNotFound, match="admission was not found"):
        service.events_page("adm-1", "tenant-b")


def test_events_page_orders_equal_timestamps_by_event_id(tmp_path):
    service = _service(tmp_path)
    with sqlite3.connect(service.database_path) as db:
        db.execute(
            "INSERT INTO agent_capability_admission_events VALUES(?,?,?,?,?,?,?)",
            ("event-a", "adm-1", "tenant-a", "actor", "approved", "{}", "2026-01-02T00:00:00Z"),
        )
        db.execute(
            "INSERT INTO agent_capability_admission_events VALUES(?,?,?,?,?,?,?)",
            ("event-z", "adm-1", "tenant-a", "actor", "approved", "{}", "2026-01-02T00:00:00Z"),
        )
    page = service.events_page("adm-1", "tenant-a", limit=20)
    tied = [item["event_id"] for item in page if item["created_at"] == "2026-01-02T00:00:00Z"]
    assert tied == ["event-a", "event-z"]


def test_list_page_returns_empty_for_unknown_agent_scope(tmp_path):
    service = _service(tmp_path)
    assert service.list_page("tenant-a", "agent-missing", "1") == []


def test_events_page_decodes_details_without_exposing_storage_column(tmp_path):
    service = _service(tmp_path)
    item = service.events_page("adm-1", "tenant-a", limit=1)[0]
    assert item["detail"] == {"index": 0}
    assert "detail_json" not in item


def test_events_page_rejects_invalid_pagination_before_database_lookup(tmp_path):
    service = _service(tmp_path)
    with pytest.raises(AdmissionError):
        service.events_page("missing", "tenant-a", limit=True)
    with pytest.raises(AdmissionError):
        service.events_page("missing", "tenant-a", offset=-1)



def test_event_page_index_matches_tenant_and_stable_ordering(tmp_path):
    service = _service(tmp_path)
    with sqlite3.connect(service.database_path) as db:
        columns = [
            row[2]
            for row in db.execute(
                "PRAGMA index_info(idx_agent_capability_admission_events_page)"
            )
        ]
    assert columns == ["tenant_id", "admission_id", "created_at", "event_id"]


def test_existing_admission_database_gets_event_page_index_without_data_loss(tmp_path):
    service = _service(tmp_path)
    with sqlite3.connect(service.database_path) as db:
        db.execute("DROP INDEX idx_agent_capability_admission_events_page")
        before = db.execute(
            "SELECT event_id FROM agent_capability_admission_events ORDER BY event_id"
        ).fetchall()

    AgentCapabilityAdmission(service.database_path, None, None, None, {})

    with sqlite3.connect(service.database_path) as db:
        indexes = {
            row[1] for row in db.execute(
                "PRAGMA index_list(agent_capability_admission_events)"
            )
        }
        after = db.execute(
            "SELECT event_id FROM agent_capability_admission_events ORDER BY event_id"
        ).fetchall()
    assert "idx_agent_capability_admission_events_page" in indexes
    assert after == before


def test_event_page_query_uses_covering_order_index(tmp_path):
    service = _service(tmp_path)
    with sqlite3.connect(service.database_path) as db:
        plan = db.execute(
            """EXPLAIN QUERY PLAN
               SELECT * FROM agent_capability_admission_events
               WHERE admission_id=? AND tenant_id=?
               ORDER BY created_at,event_id LIMIT ? OFFSET ?""",
            ("adm-1", "tenant-a", 2, 0),
        ).fetchall()
    details = " ".join(str(row[3]) for row in plan)
    assert "idx_agent_capability_admission_events_page" in details
    assert "TEMP B-TREE" not in details
