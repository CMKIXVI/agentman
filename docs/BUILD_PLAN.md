# AgentMan build plan

## Product intent

AgentMan is the unified conversational workspace and platform for creating, testing, operating, and improving AI agents and intelligent business applications.

## Product identity

AgentMan is the only product and user-facing brand. All source material is consolidated into the AgentMan codebase. Internal source provenance may be retained in engineering records where needed for licensing, attribution, and maintenance, but prior product identities must not appear in the AgentMan interface or product positioning.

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

## Consolidation approach

Use the uploaded source archives as the implementation basis:
- Reuse the existing Python backend foundations for identity, authorization, agent registry, execution, evaluation, enterprise context, and audit.
- Reuse the existing TypeScript application modules for conversational intent handling, dynamic UI, model routing, tool discovery, and run timelines.
- Reuse the existing Go capability modules for capability contracts, registry, experience, memory, learning, fitness, and evolution.

These are source-code areas, not separate products or runtime authorities. Consolidate them behind AgentMan contracts and avoid duplicate registries, databases, permission systems, or execution authorities.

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

- [x] Claude-inspired conversational shell
- [x] Workspace navigation for agents, workflows, capabilities, runs, and knowledge
- [x] Local draft interaction to validate the UI flow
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
