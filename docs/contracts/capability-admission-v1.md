# Capability admission contract v1

Capability admission binds one immutable agent version to one immutable capability
version and one reviewed server handler tuple. Admission is tenant-scoped.

## Identity inputs

Tenant, agent, agent-version, capability, capability-version, actor, and admission
identifiers must be strings containing 1–256 characters and at least one
non-whitespace character. The admission service validates but does not rewrite
identity values: existing persisted identifiers remain byte-for-byte compatible.

Revocation reasons must be strings containing 1–512 non-whitespace characters.
The stored reason is trimmed. A requester cannot approve their own proposal.

## Lifecycle

1. Propose an admission for an exact agent and capability version.
2. Verify the capability is declared by the immutable agent manifest.
3. Resolve the exact active capability and trusted server binding.
4. Require a different actor to approve the pending proposal.
5. Recheck artifact hashes and the trusted handler tuple at approval and
   execution resolution.
6. Revoke an admission with a bounded reason; revoked admissions are not
   returned as executable.

Admission does not execute a capability and does not mutate agent manifests.
The backend remains authoritative for tenant authorization and principal
permissions. This contract does not make SQLite suitable for multi-instance
production deployment.

## Compatibility

The validation boundary deliberately preserves existing tenant, agent,
capability, and version identifiers. No persisted identifier migration is
performed by this contract.

## Bounded collection reads

New callers should use `list_page` and `events_page` for collection reads.
Both accept a `limit` from 1 through 200 and an `offset` from 0 through
100000; booleans, strings, floats, and null values are invalid even though
Python treats booleans as integers. Ordering is deterministic by capability
identity/version for admissions and by event timestamp/event ID for events.
Every query includes the tenant scope. A missing or foreign-tenant admission
returns the same not-found result from `events_page`.

The original `list` and `events` methods remain available for compatibility
with existing internal callers. They are not the recommended interface for
unbounded external collection responses. The revoke update repeats the tenant
predicate in its write statement as a defense-in-depth invariant.
