# AgentMan build plan

## Product intent

AgentMan manufactures a company-specific AI workforce. A user creates a company, selects departments, and AgentMan generates the department agents, sub-agents, atomic agents, capabilities, data models, dashboards, actions, workflows and integrations.

Customers should not have to manually assemble the internal agent hierarchy.

## Product identity

AgentMan is the only product and user-facing brand. All source material is consolidated under this identity. Source provenance and licensing are handled in engineering records, not product positioning.

## Architecture

- Vercel hosts the Next.js company workspace and suitable request/response APIs.
- Supabase provides cloud authentication, PostgreSQL, Row Level Security, storage, realtime and durable queue primitives.
- Go is the primary runtime and orchestration language.
- A Go Enterprise Node runs inside customer networks for private data access, local models and on-premises execution.
- Rust remains optional for isolated or performance-critical components.
- Existing model orchestration, model routing, provider and offline-runtime concepts are reused behind provider-neutral contracts.

See `docs/HYBRID_PLATFORM_ARCHITECTURE.md` and `docs/SOURCE_FOUNDATION_AUDIT.md`.

## Product lifecycle

1. User signs in.
2. User creates a company and becomes its owner.
3. User selects departments.
4. AgentMan designs a company-specific workforce.
5. The factory creates agent hierarchies and capability bindings.
6. AgentMan proposes data structures, actions, workflows, dashboards and integrations.
7. Generated artifacts are validated and presented for review.
8. The company approves provisioning and activation.
9. Agents execute through the cloud runtime or an authorized Enterprise Node.
10. Runs are observed, evaluated and retained as evidence.
11. Learning proposes immutable candidate versions; promotion requires evaluation and approval.

## Current repository milestone

- [x] Initial Next.js conversational shell.
- [x] Measured source audit across the supplied archives.
- [x] First reusable Go capability/experience/memory/learning/registry/evolution packages.
- [x] Pure TypeScript model catalog and workload router.
- [x] Initial Supabase company, membership, department and workforce schema.
- [x] Supabase email-link authentication UI and callback.
- [x] Company creation and department selection screens connected to Supabase RPCs.
- [ ] Workforce generation and review service.
- [ ] Provisioning jobs and durable execution worker.
- [ ] Department data/action/dashboard templates.
- [ ] Model provider adapter integration and local node protocol.
- [ ] Enterprise Node registration, updates and offline recovery.
- [ ] Production security, operational and deployment validation.

## Engineering principles

- One authority for identity, tenancy, permissions, agent versions and audit.
- Contract-first APIs and versioned schemas.
- Tenant identity is derived and checked server-side.
- All model output, manifests, workflows and tool arguments are untrusted until validated.
- Use idempotency keys for state-changing operations.
- Require policy approval for consequential actions.
- Keep execution bounded, isolated, observable and recoverable.
- Evolution creates candidate versions; it never silently mutates a published version.
- Cloud outage behavior must be explicit and bounded for every on-premises node.
