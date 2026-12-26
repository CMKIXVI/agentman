from __future__ import annotations

import pytest

from app.agent_factory import AgentFactoryError, generate_role_agents
from app.company_factory import create_company_hierarchy
from app.enterprise_context import EnterpriseContextService
from app.registry import AgentNotFoundError, AgentRegistry
from app.tenant_registry import TenantRegistry


def setup(tmp_path):
    path = tmp_path / "factory.sqlite3"
    tenants = TenantRegistry(path)
    tenants.create("tenant-a", "A", "operator")
    tenants.transition("tenant-a", "active", "operator")
    context = EnterpriseContextService(path)
    registry = AgentRegistry(path)
    company = create_company_hierarchy(context, "tenant-a", "user-a",
        {"name": "Acme", "industry": "Technology", "departments": ["Sales"]})
    return context, registry, company["company_id"]


def binding():
    return {"provider_id": "provider.local", "model_id": "model.unconfigured"}


def test_factory_materializes_every_role_as_immutable_manifest(tmp_path):
    context, registry, company = setup(tmp_path)
    result = generate_role_agents(context, registry, "tenant-a", "user-a", company, binding())
    assert result["created_count"] == 4
    assert len(result["items"]) == 4
    assert all(registry.get(x["agent_id"], x["version"], "tenant-a") for x in result["items"])


def test_subagents_preserve_parent_artifact_lineage(tmp_path):
    context, registry, company = setup(tmp_path)
    result = generate_role_agents(context, registry, "tenant-a", "user-a", company, binding())
    lead = next(x for x in result["items"] if x["role_entity_id"].endswith(":sales-lead"))
    researcher = next(x for x in result["items"] if x["role_entity_id"].endswith(":lead-researcher"))
    assert researcher["parent_artifact_id"] == lead["artifact_id"]


def test_nested_atomic_agent_preserves_full_parent_chain(tmp_path):
    context, registry, company = setup(tmp_path)
    result = generate_role_agents(context, registry, "tenant-a", "user-a", company, binding())
    researcher = next(x for x in result["items"] if x["role_entity_id"].endswith(":lead-researcher"))
    atomic = next(x for x in result["items"] if x["role_entity_id"].endswith(":company-enricher"))
    assert atomic["parent_artifact_id"] == researcher["artifact_id"]


def test_role_capabilities_are_descriptive_not_granted_tools(tmp_path):
    context, registry, company = setup(tmp_path)
    result = generate_role_agents(context, registry, "tenant-a", "user-a", company, binding())
    lead = next(x for x in result["items"] if x["role_entity_id"].endswith(":sales-lead"))
    manifest = registry.get(lead["agent_id"], lead["version"], "tenant-a").manifest
    assert manifest["tools"] == []
    assert manifest["permissions"]["tool_scopes"] == []
    assert "capability:sales.pipeline.manage" in manifest["tags"]


def test_factory_requires_explicit_model_binding(tmp_path):
    context, registry, company = setup(tmp_path)
    with pytest.raises(AgentFactoryError, match="provider_id and model_id"):
        generate_role_agents(context, registry, "tenant-a", "user-a", company, {})


def test_factory_rejects_cross_company_role_parent(tmp_path):
    context, registry, company = setup(tmp_path)
    roles = context.query_entities("tenant-a", entity_type="agent_role")
    child = next(x for x in roles if x["attributes"].get("parent_id"))
    altered = dict(child["attributes"])
    altered["parent_id"] = "company:other:department:sales:agent:missing"
    context.version_entity({
        "entity_id": child["entity_id"], "entity_type": "agent_role",
        "name": child["name"], "description": child["description"],
        "attributes": altered, "assertion_class": child["assertion_class"],
        "confidence": child["confidence"],
    }, "tenant-a", "user-a", child["version"])
    with pytest.raises(AgentFactoryError, match="outside"):
        generate_role_agents(context, registry, "tenant-a", "user-a", company, binding())


def test_generation_is_idempotent_for_same_company_and_binding(tmp_path):
    context, registry, company = setup(tmp_path)
    first = generate_role_agents(context, registry, "tenant-a", "user-a", company, binding())
    second = generate_role_agents(context, registry, "tenant-a", "user-a", company, binding())
    assert first["created_count"] == 4
    assert second["created_count"] == 0
    assert second["existing_count"] == 4


def test_agent_versions_are_tenant_isolated(tmp_path):
    context, registry, company = setup(tmp_path)
    result = generate_role_agents(context, registry, "tenant-a", "user-a", company, binding())
    with pytest.raises(AgentNotFoundError):
        registry.get(result["items"][0]["agent_id"], "1.0.0", "tenant-b")


def test_company_without_roles_is_rejected(tmp_path):
    context, registry, _company = setup(tmp_path)
    context.create_entity({
        "entity_id": "company:empty", "entity_type": "company", "name": "Empty",
        "description": "", "attributes": {"slug": "empty"},
        "assertion_class": "observed_fact", "confidence": 1.0,
    }, "tenant-a", "user-a")
    with pytest.raises(AgentFactoryError, match="no generated agent roles"):
        generate_role_agents(context, registry, "tenant-a", "user-a", "company:empty", binding())


def test_factory_rejects_unsupported_model_binding_fields(tmp_path):
    context, registry, company = setup(tmp_path)
    with pytest.raises(AgentFactoryError, match="only provider_id and model_id"):
        generate_role_agents(context, registry, "tenant-a", "user-a", company,
                             {**binding(), "credential_ref": "vault://unsafe"})


def test_manifest_provenance_identifies_company_and_role(tmp_path):
    context, registry, company = setup(tmp_path)
    result = generate_role_agents(context, registry, "tenant-a", "user-a", company, binding())
    item = registry.get(result["items"][0]["agent_id"], "1.0.0", "tenant-a")
    assert item.manifest["provenance"]["origin"] == "generated"
    assert company in item.manifest["provenance"]["source_refs"]
    assert item.content_hash == result["items"][0]["content_hash"]

@pytest.mark.parametrize("bad_name", ["x" * 121])
def test_factory_rejects_invalid_role_names(tmp_path, bad_name):
    context, registry, company = setup(tmp_path)
    role = next(x for x in context.query_entities("tenant-a", entity_type="agent_role"))
    context.version_entity({"entity_id": role["entity_id"], "entity_type": "agent_role",
        "name": bad_name, "description": role["description"], "attributes": role["attributes"],
        "assertion_class": role["assertion_class"], "confidence": role["confidence"]},
        "tenant-a", "user-a", role["version"])
    with pytest.raises(AgentFactoryError, match="role names"):
        generate_role_agents(context, registry, "tenant-a", "user-a", company, binding())


@pytest.mark.parametrize("capability", ["Bad Capability", "UPPER.CASE", "../escape", "x "])
def test_factory_rejects_malformed_capability_identifiers(tmp_path, capability):
    context, registry, company = setup(tmp_path)
    role = next(x for x in context.query_entities("tenant-a", entity_type="agent_role"))
    attrs = {**role["attributes"], "capabilities": [capability]}
    context.version_entity({"entity_id": role["entity_id"], "entity_type": "agent_role",
        "name": role["name"], "description": role["description"], "attributes": attrs,
        "assertion_class": role["assertion_class"], "confidence": role["confidence"]},
        "tenant-a", "user-a", role["version"])
    with pytest.raises(AgentFactoryError, match="malformed capability"):
        generate_role_agents(context, registry, "tenant-a", "user-a", company, binding())


def test_factory_rejects_unsupported_role_kind(tmp_path):
    context, registry, company = setup(tmp_path)
    role = next(x for x in context.query_entities("tenant-a", entity_type="agent_role"))
    attrs = {**role["attributes"], "kind": "root_admin"}
    context.version_entity({"entity_id": role["entity_id"], "entity_type": "agent_role",
        "name": role["name"], "description": role["description"], "attributes": attrs,
        "assertion_class": role["assertion_class"], "confidence": role["confidence"]},
        "tenant-a", "user-a", role["version"])
    with pytest.raises(AgentFactoryError, match="unsupported role kind"):
        generate_role_agents(context, registry, "tenant-a", "user-a", company, binding())


def test_factory_rejects_atomic_parent_with_children(tmp_path):
    context, registry, company = setup(tmp_path)
    roles = context.query_entities("tenant-a", entity_type="agent_role")
    lead = next(x for x in roles if x["name"] == "Sales Lead")
    attrs = {**lead["attributes"], "kind": "atomic"}
    context.version_entity({"entity_id": lead["entity_id"], "entity_type": "agent_role",
        "name": lead["name"], "description": lead["description"], "attributes": attrs,
        "assertion_class": lead["assertion_class"], "confidence": lead["confidence"]},
        "tenant-a", "user-a", lead["version"])
    with pytest.raises(AgentFactoryError, match="atomic"):
        generate_role_agents(context, registry, "tenant-a", "user-a", company, binding())


def test_factory_rejects_nested_department_role(tmp_path):
    context, registry, company = setup(tmp_path)
    child = next(x for x in context.query_entities("tenant-a", entity_type="agent_role")
                 if x["attributes"].get("parent_id"))
    attrs = {**child["attributes"], "kind": "department"}
    context.version_entity({"entity_id": child["entity_id"], "entity_type": "agent_role",
        "name": child["name"], "description": child["description"], "attributes": attrs,
        "assertion_class": child["assertion_class"], "confidence": child["confidence"]},
        "tenant-a", "user-a", child["version"])
    with pytest.raises(AgentFactoryError, match="department roles"):
        generate_role_agents(context, registry, "tenant-a", "user-a", company, binding())


def test_factory_rejects_excessive_role_capability_count(tmp_path):
    context, registry, company = setup(tmp_path)
    role = next(x for x in context.query_entities("tenant-a", entity_type="agent_role"))
    attrs = {**role["attributes"], "capabilities": [f"capability.item{i}" for i in range(65)]}
    context.version_entity({"entity_id": role["entity_id"], "entity_type": "agent_role",
        "name": role["name"], "description": role["description"], "attributes": attrs,
        "assertion_class": role["assertion_class"], "confidence": role["confidence"]},
        "tenant-a", "user-a", role["version"])
    with pytest.raises(AgentFactoryError, match="at most 64"):
        generate_role_agents(context, registry, "tenant-a", "user-a", company, binding())


def test_factory_rejects_non_object_role_attributes(tmp_path):
    context, registry, company = setup(tmp_path)
    role = next(x for x in context.query_entities("tenant-a", entity_type="agent_role"))
    context.version_entity({"entity_id": role["entity_id"], "entity_type": "agent_role",
        "name": role["name"], "description": role["description"], "attributes": [],
        "assertion_class": role["assertion_class"], "confidence": role["confidence"]},
        "tenant-a", "user-a", role["version"])
    with pytest.raises(AgentFactoryError, match="attributes"):
        generate_role_agents(context, registry, "tenant-a", "user-a", company, binding())


def test_factory_rejects_excessive_hierarchy_depth(tmp_path):
    context, registry, company = setup(tmp_path)
    roles = context.query_entities("tenant-a", entity_type="agent_role")
    first = roles[0]
    parent = first["entity_id"]
    for index in range(9):
        item_id = f"{company}:department:sales:agent:deep-{index}"
        context.create_entity({"entity_id": item_id, "entity_type": "agent_role",
            "name": f"Deep {index}", "description": "",
            "attributes": {"role": "deep", "kind": "sub_agent", "capabilities": [],
                           "status": "draft", "manifest_version": 1, "parent_id": parent},
            "assertion_class": "observed_fact", "confidence": 1.0}, "tenant-a", "user-a")
        parent = item_id
    with pytest.raises(AgentFactoryError, match="maximum depth"):
        generate_role_agents(context, registry, "tenant-a", "user-a", company, binding())


def test_factory_rejects_duplicate_generated_agent_identifiers(tmp_path):
    context, registry, company = setup(tmp_path)
    context.create_entity({
        "entity_id": company + ":department:finance:agent:sales-lead",
        "entity_type": "agent_role", "name": "Sales Lead", "description": "",
        "attributes": {"role": "department_lead", "kind": "department",
                       "capabilities": [], "status": "draft", "manifest_version": 1,
                       "parent_id": None},
        "assertion_class": "observed_fact", "confidence": 1.0,
    }, "tenant-a", "user-a")
    with pytest.raises(AgentFactoryError, match="collide"):
        generate_role_agents(context, registry, "tenant-a", "user-a", company, binding())


def test_factory_rejects_duplicate_capability_entries(tmp_path):
    context, registry, company = setup(tmp_path)
    role = next(x for x in context.query_entities("tenant-a", entity_type="agent_role"))
    cap = role["attributes"]["capabilities"][0]
    attrs = {**role["attributes"], "capabilities": [cap, cap]}
    context.version_entity({"entity_id": role["entity_id"], "entity_type": "agent_role",
        "name": role["name"], "description": role["description"], "attributes": attrs,
        "assertion_class": role["assertion_class"], "confidence": role["confidence"]},
        "tenant-a", "user-a", role["version"])
    with pytest.raises(AgentFactoryError, match="unique"):
        generate_role_agents(context, registry, "tenant-a", "user-a", company, binding())


def test_company_factory_keeps_generated_roles_scoped_to_each_department(tmp_path):
    context, _, _ = setup(tmp_path)
    company = create_company_hierarchy(
        context,
        "tenant-a",
        "user-a",
        {"name": "Beta", "industry": "Technology", "departments": ["Sales", "Finance"]},
    )
    roles = [
        item for item in context.query_entities("tenant-a", entity_type="agent_role")
        if item["entity_id"].startswith(company["company_id"] + ":")
    ]
    assert roles
    assert all(":department:" in item["entity_id"] and ":agent:" in item["entity_id"] for item in roles)
    assert any(":department:sales:agent:" in item["entity_id"] for item in roles)
    assert any(":department:finance:agent:" in item["entity_id"] for item in roles)
    assert all(item["attributes"]["status"] == "draft" for item in roles)
