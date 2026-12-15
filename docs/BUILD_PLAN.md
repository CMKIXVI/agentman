# AgentMan build plan

## Product intent

AgentMan is the conversational product interface for the AgentBox platform. Users describe outcomes in natural language; the platform helps design, configure, test, run, and improve agents.

## System boundaries

### AgentBox — platform authority
Owns agent manifests and immutable versions, capability registry, execution jobs, evaluations, cognitive runs, identity, authorization, tenant boundaries, and audit records.

Existing backend routes include:
- `GET /health`
- `POST /v1/agents/validate`
- `POST /v1/agents`
- `GET /v1/agents/{agent_id}/versions`
- `POST /v1/cognitive-runs`
- `GET /v1/cognitive-runs/{run_id}`
- `GET /v1/cognitive-runs/{run_id}/events`
- Execution-job and evaluation endpoints

### Cognitive Fabric — experience and intent patterns
Contribute the conversational interaction model, intent interpretation concepts, dynamic UI patterns, model routing experience, and run timelines. Do not create a second source of truth for agents or executions.

### YNDRA — capability learning and evolution
Contribute reusable capability definitions, experience/lesson concepts, fitness evaluation, version lineage, and governed evolution. AgentBox remains the authority for published agent versions and execution permissions.

## First vertical slice

1. User enters a goal in the AgentMan chat.
2. AgentMan submits the goal to an AgentBox-backed design endpoint (to be implemented).
3. The design service returns a validated agent draft/manifest and any missing questions.
4. User reviews and saves the draft.
5. AgentBox registers an immutable agent version.
6. User can run a test execution in a bounded environment.
7. AgentBox records execution events and evaluation results.
8. YNDRA-derived learning proposes a candidate improvement; promotion requires evaluation and approval.

## UI milestones

- [x] Claude-inspired conversational shell
- [x] Workspace navigation for agents, workflows, capabilities, runs, and knowledge
- [x] Local draft interaction to validate the UI flow
- [ ] Authenticated AgentBox backend-for-frontend (BFF)
- [ ] Live agent registry and version details
- [ ] Agent design endpoint and structured manifest review
- [ ] Test-run console with live events
- [ ] Evaluation and comparison views
- [ ] Capability and evolution views

## Engineering principles

- AgentBox is the single authority for identity, tenancy, agent versions, execution, permissions, and audit.
- Keep provider secrets and privileged credentials server-side.
- Treat model output as untrusted input; validate manifests and tool arguments against schemas.
- Use idempotency keys for retried state-changing operations.
- Require explicit policy approval for external, financial, destructive, or otherwise consequential actions.
- Keep agent execution isolated, bounded by time/resource limits, and observable.
- Evolution creates candidate versions; it never silently mutates a published version.
- The current UI is a frontend prototype. It does not call an LLM or execute agents yet.
