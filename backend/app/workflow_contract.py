"""Versioned workflow graph validation shared by registry and API boundaries.

The first runtime contract deliberately supports linear trigger/tool workflows only.
"""
from __future__ import annotations

import math
import re
from typing import Any

_ID = re.compile(r"^[a-z0-9][a-z0-9._-]{2,127}$")
_NODE_ID = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._:-]{0,127}$")
_SEMVER = re.compile(
    r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
    r"(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$"
)
_AGENT_REF = re.compile(
    r"^[a-z0-9][a-z0-9._-]{2,127}@(0|[1-9][0-9]*)\\."
    r"(0|[1-9][0-9]*)\\.(0|[1-9][0-9]*)(?:-[0-9A-Za-z.-]+)?(?:\\+[0-9A-Za-z.-]+)?$"
)
_CAPABILITY_REF = re.compile(
    r"^[a-z0-9][a-z0-9._-]{2,127}@(0|[1-9][0-9]*)\."
    r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
    r"(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$"
)


def validate_workflow(definition: Any) -> list[dict[str, str]]:
    """Return stable, actionable validation errors; never execute user-supplied code."""
    errors: list[dict[str, str]] = []

    def add(path: str, message: str) -> None:
        errors.append({"path": path, "message": message})

    if not isinstance(definition, dict):
        return [{"path": "$", "message": "Workflow definition must be an object"}]

    # Reject Python values that cannot be represented by interoperable JSON before
    # canonical hashing or persistence. In particular, json.dumps accepts NaN by
    # default even though it is not valid JSON and downstream validators disagree.
    def check_json_value(value: Any, path: str, depth: int = 0) -> None:
        if depth > 32:
            add(path, "JSON value exceeds the maximum nesting depth of 32")
        elif value is None or isinstance(value, (str, bool, int)):
            return
        elif isinstance(value, float):
            if not math.isfinite(value):
                add(path, "Numbers must be finite JSON numbers")
        elif isinstance(value, list):
            for index, item in enumerate(value):
                check_json_value(item, f"{path}[{index}]", depth + 1)
        elif isinstance(value, dict):
            for key, item in value.items():
                if not isinstance(key, str):
                    add(path, "Object keys must be strings")
                else:
                    check_json_value(item, f"{path}.{key}", depth + 1)
        else:
            add(path, "Value is not representable in JSON")

    check_json_value(definition, "$")

    allowed_root = {"workflow_id", "version", "name", "agent_ref", "entry_node_id", "nodes", "edges"}
    for key in sorted(set(definition) - allowed_root):
        add(str(key), "Unknown workflow property")

    workflow_id = definition.get("workflow_id")
    version = definition.get("version")
    if not isinstance(workflow_id, str) or not _ID.fullmatch(workflow_id):
        add("workflow_id", "Must be a lowercase identifier of 3-128 characters")
    if not isinstance(version, str) or not _SEMVER.fullmatch(version):
        add("version", "Must be an immutable semantic version")

    name = definition.get("name")
    if not isinstance(name, str) or not name.strip() or len(name) > 160:
        add("name", "Must be a non-empty string of at most 160 characters")

    nodes = definition.get("nodes")
    if not isinstance(nodes, list) or not nodes:
        add("nodes", "Must contain at least one node")
        nodes = []
    elif len(nodes) > 100:
        add("nodes", "Must contain no more than 100 nodes")

    node_by_id: dict[str, dict[str, Any]] = {}
    for index, node in enumerate(nodes):
        path = f"nodes[{index}]"
        if not isinstance(node, dict):
            add(path, "Node must be an object")
            continue
        node_id = node.get("node_id")
        if not isinstance(node_id, str) or not _NODE_ID.fullmatch(node_id):
            add(f"{path}.node_id", "Must be a valid node identifier")
            continue
        if node_id in node_by_id:
            add(f"{path}.node_id", "Node identifiers must be unique")
            continue
        node_by_id[node_id] = node
        node_type = node.get("type")
        allowed_node = {"node_id", "type", "name"} | ({"capability_ref", "input"} if node_type == "tool" else set())
        for key in sorted(set(node) - allowed_node):
            add(f"{path}.{key}", "Unknown node property")
        if not isinstance(node_type, str) or node_type not in {"trigger", "tool"}:
            add(f"{path}.type", "Only trigger and tool nodes are supported")
        node_name = node.get("name")
        if not isinstance(node_name, str) or not node_name.strip() or len(node_name) > 160:
            add(f"{path}.name", "Must be a non-empty string of at most 160 characters")
        if node_type == "tool":
            capability_ref = node.get("capability_ref")
            if not isinstance(capability_ref, str) or not _CAPABILITY_REF.fullmatch(capability_ref):
                add(f"{path}.capability_ref", "Must pin capability_id@semantic_version")
            node_input = node.get("input", {})
            if not isinstance(node_input, dict):
                add(f"{path}.input", "Tool input must be an object")
        elif node_type == "trigger" and "capability_ref" in node:
            add(f"{path}.capability_ref", "Trigger nodes cannot declare a capability")

    entry = definition.get("entry_node_id")
    entry_is_valid = isinstance(entry, str) and entry in node_by_id
    if not entry_is_valid:
        add("entry_node_id", "Must reference an existing node")
    elif node_by_id[entry].get("type") != "trigger":
        add("entry_node_id", "The entry node must be a trigger")

    tool_nodes = [node for node in node_by_id.values() if node.get("type") == "tool"]
    agent_ref = definition.get("agent_ref")
    if tool_nodes and (not isinstance(agent_ref, str) or not _AGENT_REF.fullmatch(agent_ref)):
        add("agent_ref", "Tool workflows must pin agent_id@semantic_version")
    elif agent_ref is not None and (not isinstance(agent_ref, str) or not _AGENT_REF.fullmatch(agent_ref)):
        add("agent_ref", "Must pin agent_id@semantic_version")

    edges = definition.get("edges")
    if not isinstance(edges, list):
        add("edges", "Must be an array")
        edges = []
    elif len(edges) > 99:
        add("edges", "Must contain no more than 99 edges")

    incoming: dict[str, int] = {node_id: 0 for node_id in node_by_id}
    outgoing: dict[str, int] = {node_id: 0 for node_id in node_by_id}
    seen_edges: set[tuple[str, str, str]] = set()
    adjacency: dict[str, list[str]] = {node_id: [] for node_id in node_by_id}
    for index, edge in enumerate(edges):
        path = f"edges[{index}]"
        if not isinstance(edge, dict):
            add(path, "Edge must be an object")
            continue
        for key in sorted(set(edge) - {"source_node_id", "target_node_id", "kind"}):
            add(f"{path}.{key}", "Unknown edge property")
        source, target, kind = (
            edge.get("source_node_id"), edge.get("target_node_id"), edge.get("kind")
        )
        if not isinstance(source, str) or source not in node_by_id:
            add(f"{path}.source_node_id", "Must reference an existing node")
        if not isinstance(target, str) or target not in node_by_id:
            add(f"{path}.target_node_id", "Must reference an existing node")
        if kind != "success":
            add(f"{path}.kind", "Only success edges are supported by this runtime")
        if source == target:
            add(path, "Self-referencing edges are not supported")
        # Only hash edge identities after both endpoints have passed their
        # string checks. Malformed JSON values such as arrays and objects are
        # unhashable in Python and must produce validation errors, not exceptions.
        if isinstance(source, str) and isinstance(target, str):
            key = (source, target, str(kind))
            if key in seen_edges:
                add(path, "Duplicate edges are not allowed")
            seen_edges.add(key)
            if source in outgoing and target in incoming:
                outgoing[source] += 1
                incoming[target] += 1
                adjacency[source].append(target)

    if entry_is_valid and incoming[entry] != 0:
        add("entry_node_id", "Entry node cannot have incoming edges")
    for node_id, node in node_by_id.items():
        if node.get("type") == "trigger" and node_id != entry:
            add(f"nodes.{node_id}.type", "Only the entry node may be a trigger")
        if incoming[node_id] > 1:
            add(f"nodes.{node_id}", "Join nodes are not supported")
        if outgoing[node_id] > 1:
            add(f"nodes.{node_id}", "Branching nodes are not supported")

    if node_by_id and entry_is_valid:
        visited: set[str] = set()
        active: set[str] = set()

        def visit(node_id: str) -> None:
            if node_id in active:
                add("edges", "Workflow graph must be acyclic")
                return
            if node_id in visited:
                return
            active.add(node_id)
            for target in adjacency[node_id]:
                visit(target)
            active.remove(node_id)
            visited.add(node_id)

        visit(entry)
        for node_id in node_by_id:
            if node_id not in visited:
                add(f"nodes.{node_id}", "Every node must be reachable from the entry trigger")

    return errors
