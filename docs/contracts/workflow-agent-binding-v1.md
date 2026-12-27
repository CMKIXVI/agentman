# Workflow agent binding contract v1

## Immutable execution identity

A workflow containing tool nodes may declare a root-level `agent_ref` in the
form `agent_id@semantic_version`. The value identifies the exact immutable
agent artifact whose capability requirements authorize the workflow's tool
nodes. The reference is part of the workflow definition and therefore part of
the workflow artifact content hash.

The field is optional at the validation boundary so previously registered
workflow artifacts remain readable and can be migrated without rewriting
persisted records. When supplied during registration, the API resolves the exact
agent version in the authenticated tenant before storing the workflow artifact. A workflow with tool nodes but without a valid `agent_ref`
is not executable: the runtime fails closed before registering trusted
capability actions.

## Dispatch admission

For each tool invocation, the API resolves the exact admission using the
authenticated tenant, pinned agent ID/version, and pinned capability ID/version.
The admission service rechecks:

- The immutable agent and capability content hashes.
- The capability requirement declared by the agent manifest.
- The capability's active lifecycle state.
- The exact server-configured workload kind, handler ID, and handler version.
- The approved admission status.

The durable job payload records the admission ID, agent identity/version/hash,
capability identity/version/hash, and validated input. The trusted handler tuple
comes from the admission result, not from workflow-supplied data.

The action closure is shared by capability reference, so the agent pin is read
from each invocation context rather than captured when the action is first
registered. This prevents one workflow's agent identity from authorizing
another workflow that references the same capability version.

## Compatibility and rollout

Existing workflow records are not rewritten. Trigger-only workflows do not
need an agent pin. Existing tool workflows without `agent_ref` remain
retrievable but fail closed at execution and must be re-registered as a new
immutable workflow version with an explicit agent pin.

## Remaining execution boundary

Admission is checked before the workflow creates a durable capability job.
A worker-side recheck at claim/start is still required to close the interval
between job enqueue and actual handler execution if an admission is revoked
while a job is queued. Until that check is implemented, deployments should
treat worker-side revocation enforcement as an outstanding security gate.
