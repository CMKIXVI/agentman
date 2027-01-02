# AgentMan build plan

## Product intent

AgentMan is the unified conversational workspace and platform for creating, testing, operating, and improving AI agents and intelligent business applications. AgentMan is the only product and user-facing brand.

## Consolidation status

The migration branch now contains a first pass of the Python/FastAPI backend foundations: identity and authorization, tenant registry, agent registry and validation, execution jobs and worker, evaluation and candidate controls, enterprise context and learning, capability/workflow services, provider adapter, schemas, examples, and an initial set of backend tests.

This is not yet a complete or verified migration. Remaining work includes full source/dependency inventory, all test and schema coverage, import closure, frontend/backend integration, CI, runtime validation, security review, and operational documentation. Do not infer production readiness from source presence.

## Platform responsibilities

AgentMan owns:
- Identity, users, workspaces, and tenant boundaries
- Agent manifests, immutable versions, and registry
- Capability contracts, discovery, and composition
- Execution jobs, workers, and runtime policies
- Tool connections, secrets, and approvals
- Evaluation profiles, runs, and evidence
- Experience, memory, learning, and governed evolution
- Audit history, observability, and application UI

## First vertical slice

1. User enters a goal in the AgentMan chat.
2. AgentMan interprets the goal and identifies missing information.
3. AgentMan returns a structured agent specification.
4. User reviews and saves the draft.
5. AgentMan registers an immutable agent version.
6. User runs a bounded test execution.
7. AgentMan records events, outputs, and evaluation results.
8. AgentMan proposes evidence-backed improvements; promotion requires evaluation and approval.

## UI milestones

- [x] Conversational workspace shell and navigation
- [x] Initial backend source foundation migrated
- [ ] Complete backend dependency and test migration
- [ ] Authenticated backend-for-frontend
- [ ] Live agent registry and version details
- [ ] Agent design endpoint and structured manifest review
- [ ] Test-run console with live events
- [ ] Evaluation and comparison views
- [ ] Capability and evolution views

## Engineering principles

- One authority for identity, tenancy, agent versions, execution, permissions, and audit.
- Contract-first APIs and versioned schemas.
- Keep provider secrets and privileged credentials server-side.
- Treat model output as untrusted input; validate manifests and tool arguments.
- Use idempotency keys for retried state-changing operations.
- Require policy approval for consequential actions.
- Keep execution isolated, bounded by time/resource limits, and observable.
- Evolution creates candidate versions; it never silently mutates a published version.
- Preserve source licensing and required attribution in engineering/legal records.
