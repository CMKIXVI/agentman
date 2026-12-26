"""Generate immutable executable-agent manifests from governed company role records."""
from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from .registry import AgentRegistry, AgentNotFoundError, VersionConflictError
from .validation import validate_manifest

_SLUG = re.compile(r"[^a-z0-9._-]+")


class AgentFactoryError(ValueError):
    pass


def _slug(value: str) -> str:
    result = _SLUG.sub("-", value.strip().lower()).strip("-")
    if not result or len(result) > 80:
        raise AgentFactoryError("role name cannot be converted to a stable agent identifier")
    return result


def _depth(role: dict[str, Any]) -> int:
    parent = role.get("attributes", {}).get("parent_id")
    return 0 if not parent else 1


def generate_role_agents(
    context: Any,
    registry: AgentRegistry,
    tenant_id: str,
    actor_id: str,
    company_id: str,
    model_binding: dict[str, Any],
) -> dict[str, Any]:
    """Materialize generated roles as immutable manifests, preserving parent lineage.

    Capability names on generated roles are descriptive requirements only. They do
    not become executable tools or permissions; trusted tool admission remains a
    separate capability-governance operation.
    """
    if not all(isinstance(v, str) and v.strip() for v in (tenant_id, actor_id, company_id)):
        raise AgentFactoryError("tenant, actor and company identities are required")
    if not isinstance(model_binding, dict) or set(model_binding) - {"provider_id", "model_id"}:
        raise AgentFactoryError("model_binding must contain only provider_id and model_id")
    provider_id, model_id = model_binding.get("provider_id"), model_binding.get("model_id")
    if not all(isinstance(v, str) and v.strip() and len(v) <= 256 for v in (provider_id, model_id)):
        raise AgentFactoryError("explicit provider_id and model_id are required")
    company = context.get_entity(company_id, tenant_id)
    if company["entity_type"] != "company":
        raise AgentFactoryError("company_id does not identify a company")
    prefix = company_id + ":department:"
    roles = []
    offset = 0
    while True:
        page = context.query_entities(tenant_id, entity_type="agent_role", limit=100, offset=offset)
        roles.extend(role for role in page if role["entity_id"].startswith(prefix))
        if len(page) < 100:
            break
        offset += len(page)
    if not roles:
        raise AgentFactoryError("company has no generated agent roles")
    if len(roles) > 256:
        raise AgentFactoryError("company hierarchy exceeds the 256-agent generation limit")
    seen_ids: set[str] = set()
    seen_agent_ids: set[str] = set()
    capability_pattern = re.compile(r"^[a-z][a-z0-9]*(?:[._-][a-z0-9]+)*$")
    allowed_kinds = {"department", "sub_agent", "atomic"}
    for role in roles:
        if not isinstance(role.get("name"), str) or not role["name"].strip() or len(role["name"]) > 120:
            raise AgentFactoryError("role names must contain 1 to 120 characters")
        role_id = role.get("entity_id")
        if not isinstance(role_id, str) or not role_id.startswith(prefix) or role_id in seen_ids:
            raise AgentFactoryError("role identities must be unique and belong to the company")
        seen_ids.add(role_id)
        attrs = role.get("attributes")
        if not isinstance(attrs, dict):
            raise AgentFactoryError(f"role attributes must be an object: {role_id}")
        if attrs.get("kind") not in allowed_kinds:
            raise AgentFactoryError(f"unsupported role kind: {role_id}")
        role_slug = _slug(role_id.split(":agent:", 1)[-1])
        generated_id = "org." + _slug(company_id.removeprefix("company:")) + "." + role_slug
        if generated_id in seen_agent_ids:
            raise AgentFactoryError("role names collide after agent identifier normalization")
        seen_agent_ids.add(generated_id)
        capabilities = attrs.get("capabilities", [])
        if not isinstance(capabilities, list) or len(capabilities) > 64:
            raise AgentFactoryError(f"role capabilities must contain at most 64 entries: {role_id}")
        if any(not isinstance(item, str) or not capability_pattern.fullmatch(item) for item in capabilities):
            raise AgentFactoryError(f"role contains a malformed capability identifier: {role_id}")
        if len(capabilities) != len(set(capabilities)):
            raise AgentFactoryError(f"role capabilities must be unique: {role_id}")
    role_ids = {role["entity_id"] for role in roles}
    for role in roles:
        attrs = role.get("attributes", {})
        parent = attrs.get("parent_id")
        if parent is not None and (not isinstance(parent, str) or parent not in role_ids):
            raise AgentFactoryError(f"role parent is outside the generated company hierarchy: {role['entity_id']}")
        capabilities = attrs.get("capabilities", [])
        if (not isinstance(capabilities, list) or
                any(not isinstance(item, str) or not item.strip() for item in capabilities) or
                len(capabilities) != len(set(capabilities))):
            raise AgentFactoryError(f"invalid declared capabilities on role {role['entity_id']}")
    by_id = {role["entity_id"]: role for role in roles}
    depth_cache: dict[str, int] = {}
    def role_depth(role_id: str, visiting: set[str] | None = None) -> int:
        if role_id in depth_cache:
            return depth_cache[role_id]
        visiting = set() if visiting is None else visiting
        if role_id in visiting:
            raise AgentFactoryError("cycle detected in generated role hierarchy")
        visiting.add(role_id)
        parent = by_id[role_id]["attributes"].get("parent_id")
        depth = 0 if parent is None else role_depth(parent, visiting) + 1
        visiting.remove(role_id)
        if depth > 8:
            raise AgentFactoryError("generated role hierarchy exceeds the maximum depth of 8")
        if parent is not None and by_id[parent]["attributes"].get("kind") == "atomic":
            raise AgentFactoryError("atomic agents cannot have child roles")
        depth_cache[role_id] = depth
        return depth
    roles.sort(key=lambda item: (role_depth(item["entity_id"]), item["entity_id"]))
    now = datetime.now(UTC).isoformat()
    manifests: list[tuple[dict[str, Any], str | None, str]] = []
    artifact_by_role: dict[str, str] = {}
    for role in roles:
        attrs = role["attributes"]
        agent_id = "org." + _slug(company_id.removeprefix("company:")) + "." + _slug(role["entity_id"].split(":agent:", 1)[-1])
        parent_role = attrs.get("parent_id")
        if attrs.get("kind") == "department" and parent_role is not None:
            raise AgentFactoryError("department roles must be roots of their department hierarchy")
        parent_artifact = artifact_by_role.get(parent_role) if parent_role else None
        if parent_role and parent_artifact is None:
            raise AgentFactoryError(f"parent role must be materialized before child: {role['entity_id']}")
        capability_tags = ["capability:" + item for item in attrs.get("capabilities", [])]
        tags = ["generated", "draft", "role:" + attrs.get("role", "unspecified"),
                "kind:" + attrs.get("kind", "atomic"), *capability_tags]
        manifest = {
            "schema_version": "1.0.0",
            "agent_id": agent_id,
            "version": "1.0.0",
            "name": role["name"],
            "description": f"Generated {attrs.get('kind', 'atomic')} role for {company['name']}.",
            "purpose": f"Perform the {attrs.get('role', 'unspecified')} role within {company['name']}.",
            "behavior": {
                "objective": f"Operate within the approved scope of the {role['name']} role.",
                "instructions_ref": "prompt://generated-role/" + _slug(attrs.get("role", "unspecified")) + "/v1",
                "max_steps": 10,
                "timeout_seconds": 120,
                "retry_policy": {"max_attempts": 1, "retry_on": []},
            },
            "model_binding": {"provider_id": provider_id, "model_id": model_id},
            "tools": [],
            "memory": {"enabled": False, "read_scopes": [], "write_scopes": []},
            "permissions": {
                "tool_scopes": [], "data_scopes": [], "network_profiles": [],
                "human_approval_actions": [],
            },
            "dependencies": [],
            "runtime_targets": ["server", "local"],
            "provenance": {
                "origin": "generated", "source_refs": [role["entity_id"], company_id],
                "created_by": actor_id, "created_at": now,
            },
            "tags": tags,
        }
        errors = validate_manifest(manifest)
        if errors:
            raise AgentFactoryError(f"generated manifest for {role['entity_id']} is invalid: {errors}")
        manifests.append((manifest, parent_artifact, role["entity_id"]))
        artifact_by_role[role["entity_id"]] = f"{agent_id}@1.0.0"
    # Preflight all immutable identities before inserting any records.
    for manifest, parent, role_id in manifests:
        try:
            existing = registry.get(manifest["agent_id"], manifest["version"], tenant_id)
        except AgentNotFoundError:
            continue
        from .registry import content_hash
        if existing.content_hash != content_hash(manifest) or existing.parent_artifact_id != parent:
            raise VersionConflictError(
                f"generated role {role_id} conflicts with immutable agent {manifest['agent_id']}@1.0.0"
            )
    results = []
    for manifest, parent, role_id in manifests:
        record, created = registry.create(manifest, parent_artifact_id=parent, tenant_id=tenant_id)
        results.append({
            "role_entity_id": role_id, "agent_id": record.agent_id,
            "version": record.version, "artifact_id": f"{record.agent_id}@{record.version}",
            "parent_artifact_id": record.parent_artifact_id,
            "content_hash": record.content_hash, "created": created,
        })
    return {
        "company_id": company_id, "tenant_id": tenant_id,
        "created_count": sum(1 for item in results if item["created"]),
        "existing_count": sum(1 for item in results if not item["created"]),
        "items": results,
    }
