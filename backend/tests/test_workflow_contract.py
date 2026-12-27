from copy import deepcopy
import json
from pathlib import Path

from jsonschema import Draft202012Validator

import pytest

from app.workflow_contract import validate_workflow
from app.workflow_artifact_registry import _VERSION


def valid_workflow():
    return {
        "workflow_id": "lead-enrichment",
        "version": "1.2.3",
        "name": "Lead enrichment",
        "entry_node_id": "start",
        "nodes": [
            {"node_id": "start", "type": "trigger", "name": "Manual trigger"},
            {
                "node_id": "enrich",
                "type": "tool",
                "name": "Enrich lead",
                "capability_ref": "lead-enrichment@1.2.3",
                "input": {"lead_id": "example"},
            },
        ],
        "edges": [
            {"source_node_id": "start", "target_node_id": "enrich", "kind": "success"}
        ],
    }


def test_accepts_linear_trigger_and_tool_graph():
    assert validate_workflow(valid_workflow()) == []


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("workflow_id", "UPPERCASE"),
        ("workflow_id", "ab"),
        ("version", "1.2"),
        ("version", "01.2.3"),
        ("version", "v1.2.3"),
        ("name", ""),
        ("name", " " * 2),
        ("entry_node_id", "missing"),
        ("nodes", []),
        ("nodes", "not-an-array"),
    ],
)
def test_rejects_invalid_workflow_metadata(field, value):
    workflow = valid_workflow()
    workflow[field] = value
    assert validate_workflow(workflow)


@pytest.mark.parametrize(
    ("mutate", "expected_path"),
    [
        (lambda w: w["nodes"][1].update(type="python"), "nodes[1].type"),
        (lambda w: w["nodes"][1].update(capability_ref="unversioned"), "capability_ref"),
        (lambda w: w["nodes"][1].update(capability_ref="bad id@1.0.0"), "capability_ref"),
        (lambda w: w["nodes"][1].update(input=[]), "nodes[1].input"),
        (lambda w: w["nodes"][0].update(capability_ref="x@1.0.0"), "capability_ref"),
        (lambda w: w["nodes"][0].update(name=""), "nodes[0].name"),
        (lambda w: w["nodes"][1].update(node_id="bad id"), "node_id"),
        (lambda w: w["nodes"].append(deepcopy(w["nodes"][1])), "node_id"),
        (lambda w: w["edges"][0].update(kind="loop_back"), "kind"),
        (lambda w: w["edges"][0].update(target_node_id="absent"), "target_node_id"),
        (lambda w: w["edges"][0].update(source_node_id="absent"), "source_node_id"),
        (lambda w: w["edges"][0].update(source_node_id="start", target_node_id="start"), "edges"),
        (lambda w: w["edges"].append(deepcopy(w["edges"][0])), "Duplicate edges"),
        (lambda w: w["nodes"].append({"node_id": "orphan", "type": "tool", "name": "Orphan", "capability_ref": "orphan-tool@1.0.0"}), "reachable"),
    ],
)
def test_rejects_unsupported_or_malformed_graphs(mutate, expected_path):
    workflow = valid_workflow()
    mutate(workflow)
    errors = validate_workflow(workflow)
    assert errors
    assert any(expected_path in error["path"] or expected_path in error["message"] for error in errors)


def test_rejects_branching_graph():
    workflow = valid_workflow()
    workflow["nodes"].append({
        "node_id": "notify", "type": "tool", "name": "Notify",
        "capability_ref": "notify-lead@1.0.0",
    })
    workflow["edges"].append({
        "source_node_id": "start", "target_node_id": "notify", "kind": "success"
    })
    assert any("Branching" in error["message"] for error in validate_workflow(workflow))


def test_rejects_join_graph():
    workflow = valid_workflow()
    workflow["nodes"].append({
        "node_id": "notify", "type": "tool", "name": "Notify",
        "capability_ref": "notify-lead@1.0.0",
    })
    workflow["edges"] = [
        {"source_node_id": "start", "target_node_id": "enrich", "kind": "success"},
        {"source_node_id": "start", "target_node_id": "notify", "kind": "success"},
        {"source_node_id": "enrich", "target_node_id": "notify", "kind": "success"},
    ]
    assert any("Branching" in error["message"] or "Join" in error["message"] for error in validate_workflow(workflow))


@pytest.mark.parametrize("bad_entry", [None, [], {}, 7])
def test_malformed_entry_reference_never_raises(bad_entry):
    workflow = valid_workflow()
    workflow["entry_node_id"] = bad_entry
    assert validate_workflow(workflow)


@pytest.mark.parametrize("bad_edge", [None, [], {}, {"source_node_id": [], "target_node_id": {}, "kind": "success"}])
def test_malformed_edges_never_raise(bad_edge):
    workflow = valid_workflow()
    workflow["edges"] = [bad_edge]
    assert validate_workflow(workflow)


def test_non_object_workflow_returns_structured_error():
    errors = validate_workflow([])
    assert errors == [{"path": "$", "message": "Workflow definition must be an object"}]


def test_rejects_non_object_nodes():
    workflow = valid_workflow()
    workflow["nodes"][1] = "tool"
    assert any(error["path"] == "nodes[1]" for error in validate_workflow(workflow))


def test_rejects_cycle():
    workflow = valid_workflow()
    workflow["edges"].append({
        "source_node_id": "enrich", "target_node_id": "start", "kind": "success"
    })
    assert any("acyclic" in error["message"] for error in validate_workflow(workflow))


def test_rejects_second_trigger():
    workflow = valid_workflow()
    workflow["nodes"].append({"node_id": "another-start", "type": "trigger", "name": "Second"})
    workflow["edges"].append({
        "source_node_id": "enrich", "target_node_id": "another-start", "kind": "success"
    })
    assert any("Only the entry node" in error["message"] for error in validate_workflow(workflow))


def test_accepts_semver_prerelease_and_build_metadata():
    workflow = valid_workflow()
    workflow["version"] = "2.0.0-rc.1+build.5"
    workflow["nodes"][1]["capability_ref"] = "lead-enrichment@2.0.0-rc.1+build.5"
    assert validate_workflow(workflow) == []

@pytest.mark.parametrize(
    ("location", "property_name"),
    [
        ("root", "legacy_name"),
        ("node", "after"),
        ("edge", "condition"),
    ],
)
def test_rejects_unknown_contract_properties(location, property_name):
    workflow = valid_workflow()
    if location == "root":
        workflow[property_name] = "not-part-of-v1"
    elif location == "node":
        workflow["nodes"][1][property_name] = "start"
    else:
        workflow["edges"][0][property_name] = "always"
    errors = validate_workflow(workflow)
    assert any(property_name in error["path"] for error in errors)


def test_rejects_non_string_node_type_without_raising():
    workflow = valid_workflow()
    workflow["nodes"][1]["type"] = []
    assert validate_workflow(workflow)


def test_rejects_empty_and_overlong_names():
    workflow = valid_workflow()
    workflow["nodes"][1]["name"] = "x" * 161
    assert validate_workflow(workflow)


def test_rejects_too_many_nodes():
    workflow = valid_workflow()
    workflow["nodes"] = [
        {"node_id": f"node-{index}", "type": "trigger" if index == 0 else "tool",
         "name": f"Node {index}", **({"capability_ref": "capability-one@1.0.0"} if index else {})}
        for index in range(101)
    ]
    assert any("100" in error["message"] for error in validate_workflow(workflow))


def test_rejects_too_many_edges():
    workflow = valid_workflow()
    workflow["edges"] = [
        {"source_node_id": "start", "target_node_id": "enrich", "kind": "success"}
        for _ in range(100)
    ]
    assert any("99" in error["message"] for error in validate_workflow(workflow))

@pytest.mark.parametrize("version", ["0.0.0", "1.2.3", "2.0.0-rc.1", "1.2.3+build.7"])
def test_artifact_registry_semver_pattern_accepts_valid_versions(version):
    assert _VERSION.fullmatch(version)


@pytest.mark.parametrize("version", ["v1.2.3", "01.2.3", "1.2", "1.2.3\\\\+bad"])
def test_artifact_registry_semver_pattern_rejects_invalid_versions(version):
    assert _VERSION.fullmatch(version) is None

def test_published_json_schema_is_valid():
    root = Path(__file__).resolve().parents[2]
    schema = json.loads((root / "schemas/workflow-graph-v1.schema.json").read_text())
    Draft202012Validator.check_schema(schema)


def test_published_example_matches_json_schema():
    root = Path(__file__).resolve().parents[2]
    schema = json.loads((root / "schemas/workflow-graph-v1.schema.json").read_text())
    example = json.loads((root / "examples/workflow-graph-v1.json").read_text())
    Draft202012Validator(schema).validate(example)


def test_published_example_matches_backend_graph_validator():
    root = Path(__file__).resolve().parents[2]
    example = json.loads((root / "examples/workflow-graph-v1.json").read_text())
    assert validate_workflow(example) == []


@pytest.mark.parametrize(
    ("value", "message"),
    [
        (float("nan"), "finite JSON numbers"),
        (float("inf"), "finite JSON numbers"),
        (object(), "not representable in JSON"),
        ({1: "non-string key"}, "Object keys must be strings"),
    ],
)
def test_rejects_values_that_cannot_be_persisted_as_json(value, message):
    workflow = valid_workflow()
    workflow["nodes"][1]["input"]["metadata"] = value
    assert any(message in error["message"] for error in validate_workflow(workflow))


def test_rejects_excessively_nested_json_values():
    workflow = valid_workflow()
    value = "leaf"
    for _ in range(34):
        value = {"nested": value}
    workflow["nodes"][0]["metadata"] = value
    assert any("nesting depth of 32" in error["message"] for error in validate_workflow(workflow))


def test_accepts_finite_json_numbers_and_nested_objects():
    workflow = valid_workflow()
    workflow["nodes"][1]["input"]["metadata"] = {
        "confidence": 0.75,
        "attempts": 3,
        "labels": ["safe", None, True],
    }
    assert validate_workflow(workflow) == []


@pytest.mark.parametrize(
    ("source", "target"),
    [
        ([], "enrich"), ({}, "enrich"), (["start"], "enrich"),
        ({"node": "start"}, "enrich"), (0, "enrich"), (True, "enrich"),
        (None, "enrich"), (1.5, "enrich"),
        ("start", []), ("start", {}), ("start", ["enrich"]),
        ("start", {"node": "enrich"}), ("start", 0), ("start", False),
        ("start", None), ("start", 2.5),
    ],
)
def test_unhashable_or_non_string_edge_endpoints_return_errors(source, target):
    workflow = valid_workflow()
    workflow["edges"] = [{
        "source_node_id": source,
        "target_node_id": target,
        "kind": "success",
    }]
    errors = validate_workflow(workflow)
    assert errors
    assert any(error["path"].startswith("edges[0].") for error in errors)


@pytest.mark.parametrize("kind", [[], {}, ["success"], {"value": "success"}])
def test_unhashable_edge_kind_returns_validation_error(kind):
    workflow = valid_workflow()
    workflow["edges"][0]["kind"] = kind
    errors = validate_workflow(workflow)
    assert any(error["path"] == "edges[0].kind" for error in errors)



@pytest.mark.parametrize(
    "agent_ref",
    ["Agent@1.2.3", "agent@1.2", "agent@", "@1.2.3", "agent@01.2.3", 7, None],
)
def test_rejects_malformed_optional_agent_reference(agent_ref):
    definition = valid_workflow()
    definition["agent_ref"] = agent_ref
    assert any(error["path"] == "agent_ref" for error in validate_workflow(definition))


def test_accepts_exact_semver_agent_reference():
    definition = valid_workflow()
    definition["agent_ref"] = "sales.enrichment@2.4.1"
    assert validate_workflow(definition) == []


def test_legacy_workflow_without_agent_reference_remains_valid():
    assert validate_workflow(valid_workflow()) == []
