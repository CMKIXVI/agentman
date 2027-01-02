# Workflow graph contract v1

AgentMan v1 workflow definitions use a stable, versioned graph envelope. The JSON Schema is
[`workflow-graph-v1.schema.json`](../../schemas/workflow-graph-v1.schema.json); a valid example is
[`workflow-graph-v1.json`](../../examples/workflow-graph-v1.json). The backend's
`app.workflow_contract.validate_workflow` performs cross-reference and graph checks that JSON
Schema cannot express. Before hashing or persistence, it also rejects non-finite numbers, non-string
object keys, non-JSON runtime values, and nesting deeper than 32 levels.

## Required envelope

- `workflow_id`: lowercase stable identifier (3–128 characters).
- `version`: immutable semantic version.
- `name`: non-empty display name (maximum 160 characters).
- `entry_node_id`: the unique trigger node.
- `nodes`: 1–100 nodes with unique IDs.
- `edges`: 0–99 directed success edges.

## Supported node types

A `trigger` is the sole entry node. A `tool` pins an immutable capability using
`capability_ref: "capability-id@1.2.3"` and carries an object-valued `input`. The runtime resolves
that reference through tenant-scoped capability lifecycle state and a trusted server-side handler
registry. A workflow definition never supplies an import path or executable source.

The initial editor creates a linear chain. The validator also rejects cycles, unreachable nodes,
joins, branches, unknown properties, unpinned capabilities and unsupported node types. These
constraints intentionally match the currently implemented interpreter rather than advertising
DAG features that are not implemented.

## Execution and authority boundaries

The editor currently produces a local JSON draft only. Backend registration validates and pins
active capability versions; it does not trust client-side validation. Registration creates an
immutable artifact version. Starting a run is a separate authenticated, tenant-scoped operation
with an idempotency key. Only the server decides whether the caller is authorized to invoke the
pinned capability and whether a handler is registered.

Conditional, loop, parallel, human-approval, arbitrary-code and join semantics are not part of
v1. They must not be enabled in the UI until runtime behavior, persistence/recovery semantics,
authorization and tests are implemented together.


## Validation response v1

The non-persistent `POST /v1/workflows/validate` endpoint returns a JSON object with
`valid` and `errors`. Each error has a stable `path` and human-readable `message`.
The response shape is published in
[`workflow-validation-response-v1.schema.json`](../../schemas/workflow-validation-response-v1.schema.json). Valid and invalid response examples are available as
[`workflow-validation-success-v1.json`](../../examples/workflow-validation-success-v1.json) and
[`workflow-validation-failure-v1.json`](../../examples/workflow-validation-failure-v1.json).
A successful HTTP response is not sufficient by itself: clients must verify the response
shape and the invariant that a valid result has no errors, while an invalid result has
at least one error. The web client treats malformed or oversized response payloads as
a protocol failure and never marks the draft as validated.


## Visual studio runtime integration

The web studio uses a staged lifecycle: local draft, server validation, immutable
registration, then a separately authorized run request. The studio does not treat a
successful validation as registration or execution authority. The run request includes
the company scope, an object-valued JSON input, and an idempotency key. If the browser
cannot determine whether a request completed, it retains the same key while the user
retries the unchanged input; editing the company or input starts a new intent.

The studio exposes an explicit event refresh against the tenant/company-scoped run
events endpoint. It validates the backend `{items, count}` pagination envelope and
renders at most 200 object records. Event refresh is a snapshot operation, not a streaming subscription.
The backend remains authoritative for capability admission, tenant membership,
authorization and execution. A browser-generated idempotency key is not an authorization
credential and does not replace backend principal binding.

The browser event-page parser rejects sparse arrays, non-object records, pages larger
than 200 records, and envelopes whose `count` does not equal the returned
`items.length`. It produces a dense snapshot array and does not mutate the parsed
source collection. This is defensive client validation; tenant and run authorization
remain enforced by the backend event endpoint.
