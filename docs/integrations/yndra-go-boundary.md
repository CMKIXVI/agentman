# YNDRA Go integration boundary

Status: contract proposal; no YNDRA source has been vendored or linked yet.

This document defines the AgentMan-owned boundary for a future YNDRA adapter. It is deliberately independent of an assumed upstream package layout. The adapter must not be implemented against a guessed module path, API, or license.

## Provenance gate

Before importing or linking YNDRA, record all of the following in this document and in the dependency inventory:

- Canonical upstream repository URL and owner.
- Exact immutable commit or release tag and resolved commit SHA.
- License file path, SPDX identifier, and any attribution or redistribution conditions.
- Go module path and the package/API surface actually used.
- Whether the upstream is vendored, consumed as a module, or accessed through a separately deployed service.
- A reproducible source-integrity check for the selected revision.

A project name match or an unrelated public project called YNDRA is not sufficient evidence. Until this gate is satisfied, AgentMan must keep its adapter behind an internal interface and must not claim upstream compatibility.

## Ownership and authority

AgentMan remains authoritative for tenant identity, principal identity, capability registration, immutable versions, admission, execution authorization, audit records, evaluation policy, and promotion. The Go adapter receives a server-constructed execution context; it must never derive tenant or principal identity from workflow input or model output.

YNDRA may provide learning, memory, experience, capability reasoning, or candidate-generation functionality after its actual API is mapped. It cannot independently activate a capability, replace a pinned workflow reference, grant permissions, or promote a candidate into the active registry.

## Proposed Go boundary

The first adapter should expose a small interface owned by AgentMan rather than leaking upstream YNDRA types through the runtime:

```go
type LearningAdapter interface {
    RecordExperience(context.Context, ExperienceInput) (ExperienceReceipt, error)
    ProposeCandidate(context.Context, CandidateInput) (CandidateProposal, error)
}
```

The concrete types must be defined in the AgentMan module after the existing Go package/module layout is inspected. They should use versioned, JSON-compatible fields and avoid opaque upstream objects in persisted records.

Every call must carry a server-created tenant and principal context, a trace/correlation ID, a deadline, and an idempotency key where the operation can be retried. The adapter must enforce bounded request and response sizes, propagate cancellation, and return typed errors for invalid input, denied authority, deadline expiry, upstream unavailability, and conflict. Retries must not duplicate experience records or candidate proposals.

## Learning and promotion lifecycle

1. Record an execution outcome and its provenance as an immutable experience record.
2. Generate a candidate proposal without changing the active capability registry.
3. Validate candidate schema and compatibility against the pinned capability contract.
4. Evaluate the candidate using an isolated, reproducible evaluation dataset and policy.
5. Persist evaluation evidence, evaluator identity, policy version, and decision.
6. Require the existing AgentMan promotion authority to approve activation.
7. Publish a new immutable capability version; never mutate a version already referenced by a workflow.

A failed, incomplete, or unavailable evaluation must not be interpreted as approval. Candidate generation and evaluation must be idempotent and auditable. Promotion must be a separate operation with its own authorization check and append-only audit event.

## Compatibility and rollout

- Keep the adapter optional until provenance and contract tests pass.
- Do not change persisted AgentMan capability IDs or version references to match upstream naming.
- Translate upstream identifiers at the adapter boundary and persist only canonical AgentMan identifiers.
- Version the adapter contract independently from any upstream YNDRA release.
- Run contract tests against a fake adapter in normal CI; add upstream conformance tests only after the exact upstream revision is pinned.
- Support a disabled adapter configuration that fails closed for learning calls while leaving ordinary capability execution available.

## Required tests before enabling the adapter

- Tenant and principal context cannot be overridden by caller payloads.
- Context cancellation and deadlines reach the upstream call.
- Oversized and malformed payloads are rejected before upstream invocation.
- Retrying an identical idempotent request returns the original receipt.
- A candidate proposal cannot change active capability state.
- Missing or failed evaluation evidence cannot be promoted.
- Promotion requires AgentMan authority and writes an auditable immutable version.
- Upstream errors map to stable AgentMan error categories without leaking secrets.

## Current status

No authoritative YNDRA Go source revision or license was identified in the repository evidence reviewed for this change. This is therefore a boundary contract and provenance gate, not an implementation or a claim of YNDRA integration.
