# AgentMan hybrid platform architecture

## Product experience

A company signs in, creates its organization, selects the departments it needs, and reviews the AI workforce AgentMan proposes. AgentMan generates the workforce hierarchy and its supporting business environment: data models, dashboards, actions, workflows and integrations.

Customers do not need to understand micro-capabilities or atomic agents to use the product. Those are factory/runtime building blocks.

## Logical architecture

```text
                         AgentMan Cloud
                    Vercel + Supabase
       +------------------------------------------------+
       | Company onboarding and workspace UI            |
       | Agent Factory and composition control plane    |
       | Model routing and provider configuration      |
       | Agent/capability registry and versions         |
       | SaaS entitlements, metering and governance     |
       | Cloud dashboards and permitted telemetry       |
       +------------------------+-----------------------+
                                |
                     outbound authenticated channel
                                |
       +------------------------+-----------------------+
       |                AgentMan Enterprise Node         |
       |                                                |
       | Go agent runtime and orchestrator              |
       | Local/offline model provider adapters           |
       | Private data and integration gateway           |
       | Local action execution and policy enforcement   |
       | Durable job checkpoints and local audit         |
       +------------------------+-----------------------+
                                |
                    Company private network
             databases, files, APIs and business systems
```

Cloud-only customers may execute permitted workloads in the cloud runtime. Hybrid and on-premises customers keep private data and selected execution inside their own network. The same agent and capability contracts are used in both locations.

## Core object hierarchy

```text
Company
  └── Department
       └── Agent / Agent team
            ├── Sub-agents
            │    └── Atomic agents
            └── Capability bindings
                 └── Capabilities
                      └── Micro-capabilities
```

This is a logical composition graph, not a rigid ownership tree. Capabilities and agents can be reused by multiple teams. Every dependency is version-pinned and permission-checked.

## Generated department package

Each selected department is provisioned with:

1. A department lead/coordinator agent and specialist agents.
2. Sub-agent and atomic-agent definitions as needed.
3. Capability and micro-capability bindings.
4. Department data entities and relationships.
5. Standard CRUD and domain actions.
6. Workflows and event triggers.
7. Dashboards and KPI definitions.
8. Required integration connection specifications.
9. Permissions, approvals and audit policies.

Generation creates drafts first. Validation and company approval precede activation.

## Cloud and on-premises responsibilities

### Cloud control plane

- Company onboarding, membership and department selection.
- Agent/capability design, versioning and distribution.
- Model provider configuration and routing policy.
- Subscription, entitlements and usage metering.
- Node registration, health and signed release metadata.
- Cloud-hosted dashboards and permitted telemetry.

### Enterprise Node data plane

- Private agent execution and sub-agent coordination.
- Access to internal databases and applications.
- Local/offline model execution.
- Local integration credentials and action execution.
- Durable execution checkpoints and local audit records.
- Policy enforcement for local data and actions.

The node initiates outbound mutually authenticated connections. Cloud commands are authenticated, scoped, replay-protected and version-pinned. Local execution continues only within previously authorized policy and cached configuration during a cloud outage.

## Infrastructure choices

- Vercel: Next.js web application and suitable request/response APIs.
- Supabase: Auth, PostgreSQL, Row Level Security, Storage, Realtime and durable queue primitives.
- Go: core orchestration and Enterprise Node.
- Rust: optional isolated/high-performance components only when a measured need exists.

Long-running jobs must not depend on a single Vercel request remaining alive. They are persisted as jobs, claimed by workers/nodes, checkpointed and resumed idempotently.

## Non-negotiable boundaries

- Supabase/PostgreSQL is the cloud source of truth for company and SaaS metadata.
- Each company has a tenant boundary; UI-provided organization IDs never establish authority.
- Private customer data is not copied to cloud by default.
- Model providers are adapters behind a common contract; routing is policy-driven.
- Tool/action calls are typed, scoped and validated.
- High-impact actions require explicit approval according to company policy.
- Agent versions are immutable; evolution creates candidates and requires evaluation and promotion approval.
- The same contracts govern cloud and on-premises execution.
