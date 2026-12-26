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
