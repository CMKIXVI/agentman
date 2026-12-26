# AgentMan web-to-backend contract (v1)

This document records the narrow HTTP surface that the current backend documentation explicitly describes. It is not a promise that every workspace screen is already connected.

## Service discovery

- The backend is a Python 3.11+ FastAPI service.
- Interactive API documentation: `/docs`.
- OpenAPI document: `/openapi.json`.
- Health probe: `GET /health`.
- The web application must receive the backend origin from deployment configuration. Do not hard-code a production host or expose provider credentials in browser code.

## Agent registry

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/v1/agents/validate` | Validate a manifest without persisting it. |
| POST | `/v1/agents` | Validate and create an immutable agent version. |
| GET | `/v1/agents/{agent_id}/versions` | List immutable versions. |
| GET | `/v1/agents/{agent_id}/versions/{version}` | Retrieve a specific version. |
| POST | `/v1/agents/{agent_id}/versions/{version}/clone` | Create a derived version with parent lineage. |

## Execution

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/v1/agents/{agent_id}/versions/{version}/executions` | Invoke a configured provider for an immutable version. Requires `Idempotency-Key`. |
| GET | `/v1/executions/{execution_id}` | Retrieve persisted execution state and result. |

The documented first vertical slice is one provider invocation. The deterministic fake provider is the only adapter registered by default. Manifests declaring tools are denied until a principal-aware tool registry and authorization enforcement exist. The endpoint is synchronous and is not a durable worker queue.

## Evaluation

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/v1/evaluation-profiles/validate` | Validate an evaluation profile. |
| POST | `/v1/evaluation-profiles` | Create an immutable profile version. |
| GET | `/v1/evaluation-profiles/{profile_id}/versions` | List profile versions. |
| GET | `/v1/evaluation-profiles/{profile_id}/versions/{profile_version}` | Retrieve a profile version. |
| POST | `/v1/agents/{agent_id}/versions/{version}/evaluations` | Score caller-submitted outputs; this does not execute an agent. |
| POST | `/v1/agents/{agent_id}/versions/{version}/evaluations/execute` | Execute pinned profile inputs and score server-recorded outputs. Requires `Idempotency-Key`. |
| GET | `/v1/evaluations/{run_id}` | Retrieve an evaluation result. |
| GET | `/v1/agents/{agent_id}/versions/{version}/evaluations` | List evaluations for an agent version. |

Caller-submitted and server-recorded evaluations are distinct evidence classes. A passing evaluation or verified comparison is not an authorization to publish or deploy a candidate.

## Frontend integration rules

1. Keep the backend origin in a server-controlled environment setting; expose only a deliberately public origin if a browser request truly requires it.
2. Route privileged requests through Next.js server handlers or another trusted backend-for-frontend boundary. Never put OIDC client secrets, provider keys, database credentials, or secret-broker credentials in client bundles.
3. Treat all response bodies as untrusted. Validate status codes and parse errors without rendering raw stack traces or secrets.
4. Preserve immutable identifiers and version numbers returned by the API. Do not manufacture version IDs in the browser.
5. Send a fresh idempotency key for a new execution intent and reuse that key only when retrying the same intent.
6. Distinguish draft UI state from persisted agent versions. A local draft is not a created backend agent.
7. Distinguish caller-submitted evaluation from server-recorded execution evidence in labels and UI.
8. Do not display a run as successful until the server reports a terminal successful state.
9. Keep tool-enabled execution disabled in the UI until the backend's documented authorization and tool registry gates are satisfied.
10. Do not infer workflow endpoints from the presence of workflow schemas. The visual workflow editor/runtime is not documented as an available HTTP API in this migration slice.

## Known gaps

The current backend README explicitly identifies the following limitations: no general workflow interpreter, no production multi-instance persistence layer, no live provider by default, no general-purpose hostile-code sandbox, and no production action gateway. The web workspace is still a prototype and must not imply these facilities are live.
