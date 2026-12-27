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

## Worker dispatch enforcement and residual race

The worker independently re-resolves the admission after claiming and starting
a durable job, immediately before loading the capability contract and invoking
the statically registered handler. It compares the admission ID, agent and
capability hashes, workload kind, handler ID, and handler version against the
persisted job. It also reloads the tenant-owned immutable agent and capability
artifacts and revalidates the capability input. A queued job whose admission
has been revoked or whose immutable binding has drifted therefore fails before
the handler is dispatched.

This is a dispatch-time check, not a transaction held for the duration of the
handler. A revocation that races after the worker's final admission lookup does
not automatically cancel the durable job. An explicit durable-job cancellation
request is propagated to the parent worker while an isolated capability process
is running; the parent terminates and reaps that process, then confirms the job
cancellation. This prevents further local handler execution after cancellation
is observed, but cannot roll back an external operation already accepted by a
downstream system. Handlers that perform consequential external writes must
use downstream idempotency and authorization that can independently reject
revoked grants. The process deadline and cancellation path bound local execution
but do not provide transactional rollback for external side effects.


## Durable cancellation integration

The worker-level cancellation regression exercises the complete local path:
a running durable job receives a tenant-scoped cancellation request, the worker's
lease heartbeat observes it, the isolated handler is terminated and reaped, and
the worker confirms the terminal `cancelled` state. The append-only job event
stream must contain both `cancel_requested` and `cancelled` transitions.
Cancellation observation is heartbeat-driven, so its latency is bounded by the
configured heartbeat interval rather than being instantaneous. This does not
provide rollback for downstream operations already accepted by an external
system.


## Cancellation versus completion race

Durable job completion and cancellation requests are serialized by the job service transaction. If a cancellation request commits before the worker's completion transaction, the job becomes `cancelled`, the handler result is not published, and an append-only `cancellation_won_completion_race` event records the outcome. If completion commits first, later cancellation observes a terminal succeeded job and cannot rewrite it. This is a local durable-state guarantee; it does not roll back external side effects already accepted by a downstream system.


## Durable cancellation finalization

Cancellation is state-aware and serialized with worker claim:

- A job still in `queued` is moved directly to terminal `cancelled` in the same transaction as the cancellation request. The claim transaction cannot subsequently acquire it.
- A job already leased or running enters `cancel_requested`. The lease owner should stop local work and confirm cancellation.
- If that worker disappears, lease recovery moves the expired `cancel_requested` job to terminal `cancelled`, clears the lease/fencing token, suppresses results, and appends `cancellation_confirmed_after_lease_expiry`.
- An expired `running` job without a cancellation request remains a failed ambiguous outcome; recovery does not silently retry potentially side-effecting work.

Lease-expiry finalization fences stale workers from publishing a result through the durable job service. It cannot prove that a partitioned process stopped or reverse an external side effect already accepted downstream. Consequential handlers still require downstream authorization and idempotency.

A worker failure racing with an already committed cancellation is also finalized as `cancelled` (reason `cancellation_won_failure_race`), not `failed`. Once recovery clears an expired lease token, late completion and failure attempts from that former lease owner are rejected. This preserves cancellation precedence without treating an unrequested, ambiguous running outcome as safe to retry.



## Cancellation ownership and audit invariants

A cancellation request is tenant-scoped and intentionally returns the same
not-found outcome for a missing job and a job owned by another tenant. Repeated
requests while cancellation is pending are idempotent: the first request's
actor and timestamp remain authoritative and no duplicate transition event is
appended. Requests against terminal jobs are no-ops and cannot rewrite a
successful result or its event history.

For a job with an active lease, only the current worker/lease-token pair may
confirm local termination. A confirmation clears worker identity and lease
fencing fields and appends the terminal event. A trusted supervisor may confirm
only after recovery has established that no active lease token remains; lease
expiry is not proof that a partitioned process physically stopped.

The execution-job event ledger is protected by SQLite triggers against UPDATE
and DELETE. Event corrections are represented by subsequent events, never by
rewriting prior evidence. These guarantees apply to the single-instance SQLite
service; a multi-instance deployment requires a shared transactional store
with equivalent tenant, lease, and append-only constraints.


## Durable-job idempotency principal binding

An idempotency key is unique within a tenant, but its request fingerprint also
includes the authenticated subject ID and principal type. Replaying the same
key with the same principal and identical workload request returns the original
job. Reusing that key from a different subject or principal type is a conflict,
even when the workload payload is otherwise byte-for-byte equivalent. This
prevents a tenant peer from using a guessed or leaked key to obtain another
principal's job identifier and record. The key remains hashed at rest; the
subject binding is part of the canonical request fingerprint, not the key
storage value.

For records admitted before principal binding was introduced, the service
recognizes the legacy request fingerprint only when the row's persisted
subject ID and principal type match the replaying principal. A legacy
fingerprint never bypasses the ownership comparison. This preserves retries
across deployment without allowing a different tenant peer to retrieve the
older job through idempotency-key reuse.
