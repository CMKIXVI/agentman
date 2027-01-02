from __future__ import annotations

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, FormatChecker

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "schemas" / "cognitive-context-snapshot-v1.schema.json"
SCHEMA = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
VALIDATOR = Draft202012Validator(SCHEMA, format_checker=FormatChecker())


def valid_packet():
    return {
        "schema_version": "1.0.0",
        "policy": {
            "assertion_classes": ["observed_fact"],
            "evidence_status": "validated_only",
            "rejected_evidence_included": False,
            "raw_attributes_included": False,
        },
        "entities": [{
            "entity_id": "entity-1", "version": 1, "entity_type": "project",
            "name": "Project", "description": "A project",
            "assertion_class": "observed_fact", "confidence": 0.9,
            "content_hash": "a" * 64, "valid_from": None, "valid_to": None,
        }],
        "relationships": [{
            "relationship_id": "rel-1", "version": 1, "relationship_type": "owns",
            "source_entity_id": "entity-1", "source_version": 1,
            "target_entity_id": "entity-2", "target_version": 1,
            "assertion_class": "observed_fact", "confidence": 0.8,
            "content_hash": "b" * 64,
        }],
        "evidence": [{
            "evidence_id": "evidence-1", "entity_id": "entity-1",
            "entity_version": 1, "source_kind": "document",
            "source_ref": "doc:1", "source_hash": "c" * 64,
            "observed_at": "2026-12-01T00:00:00Z",
            "confidence": 0.95, "validation_status": "validated",
        }],
    }


def test_valid_context_snapshot_is_accepted():
    assert VALIDATOR.is_valid(valid_packet())


@pytest.mark.parametrize("field", ["schema_version", "policy", "entities", "relationships", "evidence"])
def test_required_top_level_fields_are_enforced(field):
    packet = valid_packet()
    del packet[field]
    assert not VALIDATOR.is_valid(packet)


def test_unknown_top_level_field_is_rejected():
    packet = valid_packet()
    packet["tenant_id"] = "tenant-a"
    assert not VALIDATOR.is_valid(packet)


@pytest.mark.parametrize("field", ["evidence_status", "rejected_evidence_included", "raw_attributes_included"])
def test_policy_excludes_unvalidated_or_raw_data(field):
    packet = valid_packet()
    packet["policy"][field] = "not-the-required-value" if field == "evidence_status" else True
    assert not VALIDATOR.is_valid(packet)


def test_unknown_policy_property_is_rejected():
    packet = valid_packet()
    packet["policy"]["raw_attributes"] = {}
    assert not VALIDATOR.is_valid(packet)


@pytest.mark.parametrize("value", [-0.1, 1.1, "0.8", None])
def test_entity_confidence_is_a_bounded_number(value):
    packet = valid_packet()
    packet["entities"][0]["confidence"] = value
    assert not VALIDATOR.is_valid(packet)


def test_entity_content_hash_requires_sha256_hex():
    packet = valid_packet()
    packet["entities"][0]["content_hash"] = "not-a-hash"
    assert not VALIDATOR.is_valid(packet)


def test_entity_description_is_bounded():
    packet = valid_packet()
    packet["entities"][0]["description"] = "x" * 1001
    assert not VALIDATOR.is_valid(packet)


def test_entity_version_must_be_positive():
    packet = valid_packet()
    packet["entities"][0]["version"] = 0
    assert not VALIDATOR.is_valid(packet)


def test_entity_assertion_class_uses_the_known_vocabulary():
    packet = valid_packet()
    packet["entities"][0]["assertion_class"] = "model_guess"
    assert not VALIDATOR.is_valid(packet)


def test_relationship_versions_must_be_positive():
    packet = valid_packet()
    packet["relationships"][0]["target_version"] = 0
    assert not VALIDATOR.is_valid(packet)


def test_relationship_cannot_have_unknown_properties():
    packet = valid_packet()
    packet["relationships"][0]["weight"] = 3
    assert not VALIDATOR.is_valid(packet)


def test_evidence_must_be_validated():
    packet = valid_packet()
    packet["evidence"][0]["validation_status"] = "pending"
    assert not VALIDATOR.is_valid(packet)


def test_evidence_timestamp_must_be_rfc3339_date_time():
    packet = valid_packet()
    packet["evidence"][0]["observed_at"] = "yesterday"
    assert not VALIDATOR.is_valid(packet)


def test_evidence_source_hash_is_nullable_or_sha256():
    packet = valid_packet()
    packet["evidence"][0]["source_hash"] = "bad"
    assert not VALIDATOR.is_valid(packet)


def test_context_snapshot_requires_at_least_one_entity():
    packet = valid_packet()
    packet["entities"] = []
    assert not VALIDATOR.is_valid(packet)


def test_relationships_and_evidence_may_be_empty():
    packet = valid_packet()
    packet["relationships"] = []
    packet["evidence"] = []
    assert VALIDATOR.is_valid(packet)


def test_entity_collection_limit_is_enforced():
    packet = valid_packet()
    packet["entities"] = [packet["entities"][0]] * 13
    assert not VALIDATOR.is_valid(packet)


def test_relationship_collection_limit_is_enforced():
    packet = valid_packet()
    packet["relationships"] = [packet["relationships"][0]] * 25
    assert not VALIDATOR.is_valid(packet)


def test_evidence_collection_limit_is_enforced():
    packet = valid_packet()
    packet["evidence"] = [packet["evidence"][0]] * 37
    assert not VALIDATOR.is_valid(packet)
