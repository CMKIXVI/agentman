"""Atomic company, department and role-hierarchy generation over Enterprise Context."""
from __future__ import annotations

import re
from typing import Any

from .enterprise_context import (
    ContextConflictError,
    ContextValidationError,
    _canonical,
    _digest,
    _now,
)

_SLUG = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


def _slug(value: str) -> str:
    normalized = re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-")
    if not _SLUG.fullmatch(normalized):
        raise ContextValidationError(
            "company and department names must produce valid 1-to-63-character slugs"
        )
    return normalized


def normalize_company_name(value: Any) -> tuple[str, str]:
    """Return the stable company slug and trimmed display label."""
    if not isinstance(value, str) or not value.strip() or len(value) > 120:
        raise ContextValidationError("company name must contain 1 to 120 characters")
    label = value.strip()
    return _slug(label), label


def normalize_industry(value: Any) -> str:
    """Validate and trim an optional industry label."""
    if not isinstance(value, str) or len(value) > 120:
        raise ContextValidationError("industry must be a string of at most 120 characters")
    return value.strip()


def normalize_department_names(departments: Any) -> list[tuple[str, str]]:
    """Validate and normalize department labels before deriving persisted IDs."""
    if not isinstance(departments, list) or not 1 <= len(departments) <= 30:
        raise ContextValidationError("provide between 1 and 30 departments")
    normalized: list[tuple[str, str]] = []
    for raw_name in departments:
        if not isinstance(raw_name, str) or not raw_name.strip() or len(raw_name) > 120:
            raise ContextValidationError("each department name must contain 1 to 120 characters")
        label = raw_name.strip()
        normalized.append((_slug(label), label))
    slugs = [slug for slug, _ in normalized]
    if len(set(slugs)) != len(slugs):
        raise ContextValidationError("department names must be unique after normalization")
    return normalized


def _templates(name: str) -> list[dict[str, Any]]:
    def leaf(label: str, role: str, *capabilities: str) -> dict[str, Any]:
        return {"name": label, "role": role, "kind": "sub_agent",
                "capabilities": list(capabilities), "children": []}
    key = " ".join(name.lower().split())
    catalog = {
        "sales": [{"name":"Sales Lead","role":"department_lead","kind":"department",
          "capabilities":["sales.pipeline.read","sales.pipeline.manage","sales.forecast"],
          "children":[{"name":"Lead Researcher","role":"lead_research","kind":"sub_agent",
            "capabilities":["sales.lead.research"],"children":[
              {"name":"Company Enricher","role":"company_enrichment","kind":"atomic",
               "capabilities":["web.research"],"children":[]}]},
            leaf("Account Executive","account_executive","sales.opportunity.manage","sales.email.draft")]}],
        "human resources": [{"name":"People Lead","role":"department_lead","kind":"department",
          "capabilities":["hr.people.read","hr.people.manage","hr.policy.answer"],
          "children":[leaf("Talent Partner","talent_partner","hr.candidate.screen","hr.interview.coordinate"),
                      leaf("People Operations","people_operations","hr.onboarding","hr.leave.manage")]}],
        "project management": [{"name":"Project Lead","role":"department_lead","kind":"department",
          "capabilities":["projects.read","projects.manage","projects.risk.review"],
          "children":[leaf("Project Planner","project_planner","projects.plan","projects.schedule"),
                      leaf("Delivery Analyst","delivery_analyst","projects.status.report","projects.risk.detect")]}],
        "finance": [{"name":"Finance Lead","role":"department_lead","kind":"department",
          "capabilities":["finance.ledger.read","finance.forecast"],
          "children":[leaf("Accounts Analyst","accounts_analyst","finance.invoice.review","finance.reconcile")]}],
        "customer support": [{"name":"Support Lead","role":"department_lead","kind":"department",
          "capabilities":["support.queue.read","support.quality.review"],
          "children":[leaf("Support Specialist","support_specialist","support.ticket.classify","support.reply.draft")]}],
    }
    return catalog.get(key, [{"name":name.strip()+" Lead","role":"department_lead","kind":"department",
        "capabilities":["tasks.create","tasks.read","tasks.update"],
        "children":[leaf(name.strip()+" Coordinator","department_coordinator","tasks.coordinate")]}])


def create_company_hierarchy(context, tenant_id: str, actor_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Create the full generated hierarchy in one SQLite transaction; IDs are tenant-stable."""
    if not isinstance(payload, dict):
        raise ContextValidationError("company hierarchy payload must be an object")
    if not isinstance(tenant_id, str) or not tenant_id.strip() or len(tenant_id) > 256:
        raise ContextValidationError("tenant identity must contain 1 to 256 characters")
    company_slug, company_name = normalize_company_name(payload.get("name"))
    industry = normalize_industry(payload.get("industry", ""))
    departments = normalize_department_names(payload.get("departments"))
    context._validate_actor(actor_id)
    company_id = "company:" + company_slug
    rows: list[dict[str, Any]] = []
    links: list[dict[str, Any]] = []

    def add_entity(entity_id: str, entity_type: str, label: str, attrs: dict[str, Any]) -> None:
        item = {"entity_id":entity_id,"entity_type":entity_type,"name":label,
                "description":"","attributes":attrs,"assertion_class":"observed_fact","confidence":1.0}
        context._validate(context._entity_validator, item, "company hierarchy entity")
        rows.append(item)

    def add_link(rel_id: str, rel_type: str, source: str, target: str, attrs: dict[str, Any]) -> None:
        item = {"relationship_id":rel_id,"relationship_type":rel_type,
                "source_entity_id":source,"source_version":1,
                "target_entity_id":target,"target_version":1,"attributes":attrs,
                "assertion_class":"observed_fact","confidence":1.0}
        context._validate(context._relationship_validator, item, "company hierarchy relationship")
        links.append(item)

    add_entity(company_id, "company", company_name, {"slug":company_slug,"industry":industry})
    generated_agents = 0
    for dept_slug, raw_name in departments:
        dept_id = f"{company_id}:department:{dept_slug}"
        add_entity(dept_id, "department", raw_name, {"slug":dept_slug})
        add_link(f"{dept_id}:belongs-to", "belongs_to", dept_id, company_id, {})
        def walk(template: dict[str, Any], parent_id: str | None, department_id: str = dept_id) -> str:
            nonlocal generated_agents
            role = template["role"]
            agent_id = f"{department_id}:agent:{_slug(template['name'])}"
            add_entity(agent_id, "agent_role", template["name"],
                {"role":role,"kind":template["kind"],"capabilities":template["capabilities"],
                 "status":"draft","manifest_version":1,"parent_id":parent_id})
            add_link(f"{agent_id}:in-department", "member_of", agent_id, department_id, {})
            if parent_id:
                add_link(f"{agent_id}:reports-to", "reports_to", agent_id, parent_id, {})
            generated_agents += 1
            for child in template["children"]:
                walk(child, agent_id)
            return agent_id
        for template in _templates(raw_name):
            walk(template, None)

    now = _now()
    with context._connection() as db:
        db.execute("BEGIN IMMEDIATE")
        for item in rows:
            exists = db.execute("SELECT 1 FROM context_entities WHERE tenant_id=? AND entity_id=?",
                                (tenant_id,item["entity_id"])).fetchone()
            if exists:
                raise ContextConflictError(f"Company hierarchy identity already exists: {item['entity_id']}")
        for item in links:
            exists = db.execute("SELECT 1 FROM context_relationships WHERE tenant_id=? AND relationship_id=?",
                                (tenant_id,item["relationship_id"])).fetchone()
            if exists:
                raise ContextConflictError(f"Company hierarchy relationship already exists: {item['relationship_id']}")
        for item in rows:
            digest = _digest(item)
            db.execute("""INSERT INTO context_entities
                (tenant_id,entity_id,version,entity_type,name,description,attributes_json,
                 assertion_class,confidence,valid_from,valid_to,content_hash,created_at,created_by)
                VALUES (?,?,1,?,?,?,?,?,1.0,NULL,NULL,?,?,?)""",
                (tenant_id,item["entity_id"],item["entity_type"],item["name"],item["description"],
                 _canonical(item["attributes"]),item["assertion_class"],digest,now,actor_id))
            context._append_event(db,tenant_id,"context.entity.created","entity",item["entity_id"],1,
                                  actor_id,{"content_hash":digest},observed_at=now)
        for item in links:
            digest = _digest(item)
            db.execute("""INSERT INTO context_relationships
                (tenant_id,relationship_id,version,relationship_type,source_entity_id,source_version,
                 target_entity_id,target_version,attributes_json,assertion_class,confidence,
                 valid_from,valid_to,content_hash,created_at,created_by)
                VALUES (?,?,1,?,?,?,?,?,?,?,1.0,NULL,NULL,?,?,?)""",
                (tenant_id,item["relationship_id"],item["relationship_type"],item["source_entity_id"],1,
                 item["target_entity_id"],1,_canonical(item["attributes"]),item["assertion_class"],
                 digest,now,actor_id))
            context._append_event(db,tenant_id,"context.relationship.created","relationship",
                                  item["relationship_id"],1,actor_id,{"content_hash":digest},observed_at=now)
    return {"company_id":company_id,"tenant_id":tenant_id,"name":company_name,
            "slug":company_slug,"industry":industry.strip(),"department_count":len(departments),
            "agent_role_count":generated_agents,"entity_count":len(rows),
            "relationship_count":len(links),"created_at":now}
