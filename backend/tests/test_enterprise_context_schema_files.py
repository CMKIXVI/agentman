from __future__ import annotations

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[2]
SCHEMAS = {
    "entity": "enterprise-context-entity-v1.schema.json",
    "relationship": "enterprise-context-relationship-v1.schema.json",
    "evidence": "enterprise-context-evidence-v1.schema.json",
    "event": "enterprise-context-event-v1.schema.json",
}


@pytest.fixture(params=tuple(SCHEMAS))
def validator(request):
    path = ROOT / "schemas" / SCHEMAS[request.param]
    schema = json.loads(path.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return request.param, Draft202012Validator(schema, format_checker=FormatChecker())


def test_all_enterprise_context_schemas_are_draft_2020_12(validator):
    _name, instance = validator
    assert isinstance(instance, Draft202012Validator)


@pytest.mark.parametrize(
    ("name", "payload"),
    [
        ("entity", {
            "entity_id": "app.alpha", "entity_type": "application", "name": "Alpha",
            "assertion_class": "observed_fact", "confidence": 1.0,
        }),
        ("relationship", {
            "relationship_id": "rel.alpha", "relationship_type": "uses_database",
            "source_entity_id": "app.alpha", "source_version": 1,
            "target_entity_id": "db.alpha", "target_version": 1,
            "assertion_class": "inferred", "confidence": 0.9,
        }),
        ("evidence", {
            "evidence_id": "evidence.alpha", "entity_id": "app.alpha",
            "entity_version": 1, "source_kind": "database_metadata",
            "source_ref": "postgres://catalog/public/applications",
            "observed_at": "2027-01-02T00:00:00Z", "confidence": 1.0,
            "validation_status": "unverified",
        }),
        ("event", {
            "event_id": "0123456789abcdef0123456789abcdef",
            "event_type": "context.entity.created", "object_type": "entity",
            "object_id": "app.alpha", "object_version": 1, "source_ref": None,
            "observed_at": "2027-01-02T00:00:00Z", "payload": {"content_hash": "a" * 64},
        }),
    ],
)
def test_minimal_context_payloads_match_runtime_contract(validator, name, payload):
    schema_name, instance = validator
    if schema_name != name:
        pytest.skip("payload belongs to another schema")
    assert instance.is_valid(payload)


@pytest.mark.parametrize("field,value", [
    ("entity_id", ""), ("entity_type", ""), ("name", ""),
    ("confidence", 1.01), ("confidence", -0.01), ("unexpected", True),
])
def test_entity_schema_rejects_invalid_identity_confidence_and_unknown_fields(field, value):
    schema = json.loads((ROOT / "schemas" / SCHEMAS["entity"]).read_text(encoding="utf-8"))
    instance = Draft202012Validator(schema, format_checker=FormatChecker())
    payload = {
        "entity_id": "app.alpha", "entity_type": "application", "name": "Alpha",
        "assertion_class": "observed_fact", "confidence": 1.0,
    }
    payload[field] = value
    assert not instance.is_valid(payload)


def test_evidence_schema_rejects_self_asserted_unknown_status():
    schema = json.loads((ROOT / "schemas" / SCHEMAS["evidence"]).read_text(encoding="utf-8"))
    instance = Draft202012Validator(schema, format_checker=FormatChecker())
    payload = {
        "evidence_id": "evidence.alpha", "entity_id": "app.alpha", "entity_version": 1,
        "source_kind": "database_metadata", "source_ref": "postgres://catalog/public/applications",
        "observed_at": "2027-01-02T00:00:00Z", "confidence": 1.0,
        "validation_status": "approved",
    }
    assert not instance.is_valid(payload)


@pytest.mark.parametrize(
    ("relationship_id", "relationship_version"),
    [("rel.alpha", None), (None, 1), ("rel.alpha", 1)],
)
def test_evidence_relationship_reference_requires_a_complete_version_pin(
    relationship_id, relationship_version
):
    schema = json.loads((ROOT / "schemas" / SCHEMAS["evidence"]).read_text(encoding="utf-8"))
    instance = Draft202012Validator(schema, format_checker=FormatChecker())
    payload = {
        "evidence_id": "evidence.alpha", "entity_id": "app.alpha", "entity_version": 1,
        "source_kind": "database_metadata", "source_ref": "postgres://catalog/public/applications",
        "observed_at": "2027-01-02T00:00:00Z", "confidence": 1.0,
        "validation_status": "unverified",
    }
    if relationship_id is not None:
        payload["relationship_id"] = relationship_id
    if relationship_version is not None:
        payload["relationship_version"] = relationship_version
    assert instance.is_valid(payload) is (relationship_id is None and relationship_version is None or relationship_id is not None and relationship_version is not None)
