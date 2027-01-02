# AgentMan web-to-backend contract (v1)

This document records routes verified in `backend/app/main.py` and the backend README. It is not a promise that every workspace screen is connected.

## Service discovery

- Backend: Python 3.11+ FastAPI service.
- Interactive API documentation: `/docs`; OpenAPI: `/openapi.json`.
- Health probe: `GET /health`, returns `{ "status": "ok", "service": "agentman-api" }`.
- The web application must receive the backend origin from deployment configuration. Never hard-code a production host or expose provider credentials in browser code.

## Agent registry

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/v1/agents/validate` | Validate a manifest without persisting it. |
| POST | `/v1/agents` | Validate and create an immutable agent version. |
| GET | `/v1/agents/{agent_id}/versions` | List immutable versions. |
| GET | `/v1/agents/{agent_id}/versions/{version}` | Retrieve a specific version. |
| POST | `/v1/agents/{agent_id}/versions/{version}/clone` | Create a derived version with parent lineage. |

## Agent execution and evaluation

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/v1/agents/{agent_id}/versions/{version}/executions` | Invoke a configured provider for an immutable version. Requires `Idempotency-Key`. |
| GET | `/v1/executions/{execution_id}` | Retrieve persisted execution state and result. |
| POST | `/v1/evaluation-profiles/validate` | Validate an evaluation profile. |
| POST | `/v1/evaluation-profiles` | Create an immutable profile version. |
| GET | `/v1/evaluation-profiles/{profile_id}/versions` | List profile versions. |
| GET | `/v1/evaluation-profiles/{profile_id}/versions/{profile_version}` | Retrieve a profile version. |
| POST | `/v1/agents/{agent_id}/versions/{version}/evaluations` | Score caller-submitted outputs; this does not execute an agent. |
| POST | `/v1/agents/{agent_id}/versions/{version}/evaluations/execute` | Execute pinned profile inputs and score server-recorded outputs. Requires `Idempotency-Key`. |
| GET | `/v1/evaluations/{run_id}` | Retrieve an evaluation result. |
| GET | `/v1/agents/{agent_id}/versions/{version}/evaluations` | List evaluations for an agent version. |

The deterministic fake provider is registered by default. Tool-enabled agent manifests are denied by the initial agent execution adapter. Execution-backed evaluation is synchronous; it is not a durable batch queue. Caller-submitted and server-recorded evaluations are distinct evidence classes. A passing evaluation or verified comparison does not authorize publication or deployment.

## Workflow artifacts and runtime

The backend does expose a workflow artifact registry and a durable SQLite-backed run runtime. This is not a visual editor, general-purpose DAG engine, or production multi-instance orchestration service.

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/v1/workflows/validate` | Validate graph structure without persistence or capability resolution; returns `{valid, errors}`. |

The validation route requires an authenticated principal with an active tenant and an explicit `workflow.registry` / `workflow.validate` grant scoped to the requested `workflow_id`. Authorization is evaluated before graph validation; a matching deny policy overrides an allow. The route validates structure only and does not check whether pinned capabilities are registered or active.
| POST | `/v1/workflows` | Validate and register an immutable, tenant-scoped workflow version; capability dependencies are pinned. |
| GET | `/v1/workflows` | List tenant workflow artifacts (bounded pagination). |
| GET | `/v1/workflows/{workflow_id}/versions/{version}` | Retrieve an immutable workflow definition and dependency pins. |
| POST | `/v1/workflows/{workflow_id}/versions/{version}/runs` | Start a run. Requires `Idempotency-Key`; body includes `company_id` and optional workflow `input`. |
| POST | `/v1/workflow-runs/{run_id}/resume` | Resume a run waiting on its single capability job; requires `company_id` query parameter. |
| POST | `/v1/workflow-runs/reconcile` | Reconcile recoverable runs for a company; requires `company_id`. |
| GET | `/v1/workflow-runs` | List runs for a company; requires `company_id`. |
| GET | `/v1/workflow-runs/{run_id}` | Retrieve a run; requires `company_id`. |
| GET | `/v1/workflow-runs/{run_id}/events` | Read run events; requires `company_id`. |

Runtime constraints verified in `backend/app/workflow_runtime.py`:

- Only `trigger` and `tool` node types are currently admitted by the interpreter. Other node types fail closed.
- Tool nodes must pin a capability version. Dispatch resolves only a server-registered action and checks tenant capability state, principal scope, input schema and authorization.
- A pending capability job moves the run to `waiting`; resume expects exactly one waiting capability job.
- Input is limited to 262,144 serialized bytes; individual node output is limited to 65,536 bytes and pending-job references to 4,096 bytes.
- Runs, node checkpoints, resume leases and append-only events are persisted in SQLite. SQLite remains a single-instance development store.
- Conditional/branching, loop, parallel, human-approval and arbitrary-code nodes are not implied by the presence of graph schemas. Do not expose them as supported editor nodes until runtime semantics and tests prove support.

The response contract is published in [`workflow-validation-response-v1.schema.json`](../../schemas/workflow-validation-response-v1.schema.json). The same-origin proxy at `POST /api/workflows/validate` enforces request and response byte limits while streaming, a bounded bearer header, strict `Content-Length` syntax, and a 10-second upstream timeout. The browser client validates the response shape before changing draft state.

The browser-side response parser has deterministic Node.js contract tests (`npm run test:contracts`), and CI runs them before TypeScript typechecking and the production build. These tests exercise malformed payloads, inconsistent validity/error combinations, and bounded error fields.

The structural validation endpoint is authorization-protected (`workflow.registry` / `workflow.validate`) and deliberately does not resolve active capability pins; registration remains the authoritative capability-resolution and persistence boundary. A successful structural validation therefore does not guarantee that a workflow can be registered.

The frontend includes an ordered trigger/tool draft editor and a same-origin Next.js validation proxy at `POST /api/workflows/validate`. The proxy forwards only a caller-provided OIDC bearer token to the fixed backend validation route; it never accepts a backend URL from the browser or uses a shared service credential. The editor invokes this proxy, but the workspace does not yet implement OIDC sign-in/token acquisition, so validation returns an authentication-required response until a trusted frontend session supplies the bearer token. Validation remains non-persistent; local editor state remains a draft until registration returns an immutable workflow ID/version. The editor now emits the same v1 field names as the backend registry contract (`workflow_id`, `version`, `entry_node_id`, `node_id`, `capability_ref`, and `success` edges). The backend's `validate_workflow` function is the authoritative structural and graph validator; the JSON Schema at `schemas/workflow-graph-v1.schema.json` describes the same supported shape. The editor performs only client-side completeness checks. Server-side validation and registration remain disconnected.

## Capability registry and admission

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/v1/capabilities` | Register a tenant-scoped capability contract. |
| GET | `/v1/capabilities` | List tenant capabilities. |
| POST | `/v1/agents/{agent_id}/versions/{version}/capability-admissions` | Propose binding a capability version to an agent version. |
| GET | `/v1/agents/{agent_id}/versions/{version}/capability-admissions` | List admissions for an agent version. |
| POST | `/v1/agent-capability-admissions/{admission_id}/approve` | Approve an admission under authorization policy. |
| POST | `/v1/agent-capability-admissions/{admission_id}/revoke` | Revoke an admission. |
| GET | `/v1/agent-capability-admissions/{admission_id}/events` | Read admission events. |
| POST | `/v1/agents/{agent_id}/versions/{version}/capabilities/{capability_id}/jobs` | Queue an admitted capability invocation. Requires `Idempotency-Key` and `capability_version` query parameter. |

Capability jobs fail closed unless the exact capability version is admitted and bound to a reviewed server-side handler allowlist. The worker's handler registry is empty by default. A trusted handler process boundary is not a hostile-code sandbox.

## Frontend integration rules

1. Keep the backend origin in a server-controlled environment setting. Do not hard-code a production host.
2. Route privileged requests through Next.js server handlers or another trusted backend-for-frontend boundary. The workflow validation proxy forwards only the incoming bearer token to a fixed server-configured backend route. Never put OIDC client secrets, provider keys, database credentials or secret-broker credentials in client bundles.
3. Treat response bodies as untrusted. Validate status codes and parse errors without rendering raw stack traces or secrets.
4. Preserve immutable identifiers and version numbers returned by the API. Do not manufacture version IDs in the browser.
5. Send a fresh idempotency key for a new execution intent and reuse it only when retrying that same intent. Workflow run idempotency is scoped to tenant and company, and the canonical request fingerprint also binds the authenticated subject; another subject reusing the same key receives a conflict rather than the original run.
6. Distinguish local drafts from persisted agent/workflow versions.
7. Distinguish caller-submitted evaluation from server-recorded execution evidence.
8. Do not display a run as successful until the server reports a terminal successful state.
9. Keep tool/capability execution disabled until the admission, handler and authorization gates are satisfied.
10. Do not infer support for a graph node from a schema alone; check the runtime's supported node types.

## Known gaps

- The visual workflow editor can call the same-origin validation proxy, but authenticated validation remains unavailable until frontend OIDC session/token integration is implemented. Registration, version retrieval, run creation and event inspection are not yet connected.
- Workflow execution currently admits only trigger/tool nodes; richer graph semantics require implementation and tests.
- SQLite is not a multi-instance production persistence layer.
- The agent provider path does not provide a general-purpose hostile-code sandbox or production action gateway.
- Capability handler isolation is a trusted-code boundary, not a sandbox; OS hardening and credential isolation remain deployment responsibilities.
- The web workspace is still a prototype. Its current local chat and draft interactions must not be represented as live model execution or persisted backend actions.

### Validation response strictness

The browser parser enforces the published response schema, including `additionalProperties: false` at the response and individual error levels. Unknown fields are rejected rather than silently ignored, so backend-only diagnostics cannot accidentally become a browser contract. The same-origin proxy accepts only the `application/json` media type (optionally with parameters), rejects malformed or mismatched declared request lengths, and retains the streaming byte ceiling. These checks are transport hardening; they do not replace OIDC session acquisition or backend authorization.


### Backend origin configuration

The workflow validation proxy resolves `AGENTMAN_API_URL` through a shared server-only origin parser. Configuration must be an absolute HTTP(S) origin, without user information, a path, query, or fragment. Production requires HTTPS. The development-only loopback default is not used in test or production environments. Fixed API paths are appended only after this validation; browsers cannot supply or override the origin.


## Same-origin workflow registry proxy

The Next.js server exposes `GET/POST /api/workflows` and `GET /api/workflows/{workflowId}/versions/{version}`. These routes forward only the caller-provided bearer token to fixed FastAPI registry paths. Listing pagination is validated before forwarding; registration accepts only a JSON object containing a workflow definition. Request and response bodies are bounded, JSON media types and declared byte lengths are checked, redirects are rejected, and responses are non-cacheable. These routes do not create an application session or obtain OIDC tokens: until the frontend supplies a verified bearer token, they fail with 401. Registration remains the backend's authoritative immutable-version and capability-pin boundary.


The same-origin proxy also exposes `POST /api/workflows/{workflowId}/versions/{version}/runs`, `GET /api/workflow-runs/{runId}?company_id=...`, and `GET /api/workflow-runs/{runId}/events?company_id=...&limit=...`. Run creation requires a bounded `Idempotency-Key` and an explicit company ID; read operations require both run ID and company ID. These routes forward the caller bearer token and preserve backend tenant/principal authorization. The proxy does not accept browser-supplied backend origins, does not mint identity claims, and does not replace backend authorization.


### Workflow proxy identity-header integrity

The same-origin workflow proxy treats the caller's bearer authorization as a protected identity header. Optional upstream extension headers are allowlisted to `Idempotency-Key`; they cannot replace `authorization`, `accept`, host, or forwarding headers. Invalid extension names or values fail before an upstream request is made. The proxy contract tests cover attempted authorization replacement, routing-header injection, malformed idempotency keys, and invalid bearer values.


### Same-origin run-scope validation

The Next.js run-detail and event proxies require a canonical `company_id` resource identifier before forwarding. Both use the shared workflow identifier rules (non-empty, at most 256 characters, no path separators, dot segments, or control bytes). Run and event paths are assembled through the shared v1 path builder; query parameters are encoded with `URLSearchParams`. This is input hardening only: the backend remains authoritative for tenant membership and run ownership.


### Pure workflow request guards

Header construction, identifier validation, idempotency-key validation, and bounded pagination parsing live in `src/lib/http/workflow-guards.ts`. This module has no Next.js dependency, so its deterministic contract tests can run directly under Node. The server-only proxy imports and re-exports the same functions to preserve existing route imports while keeping framework types out of pure guard tests.


### Contract test and typecheck findings (2026-12-27)

GitHub Actions run 183 executed all 46 frontend contract tests successfully after the pure guards were separated from the Next.js proxy. TypeScript checking then exposed a pre-existing malformed nested conditional in `src/app/page.tsx`; the workflow workspace section was corrected in the migration branch. The same run's backend lint step reported 53 Ruff findings and skipped pytest; these remain an explicit backend verification blocker.
