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

## HTTP collection endpoints

The FastAPI collection endpoints expose the bounded service methods directly:

- `GET /v1/agents/{agent_id}/versions/{version}/capability-admissions`
- `GET /v1/agent-capability-admissions/{admission_id}/events`

Both accept `limit` (default 100, range 1–200) and `offset` (default 0,
range 0–100000). Responses contain `items`, `limit`, `offset`, and
`next_offset`. A null `next_offset` means the returned page was shorter
than the requested limit. A full final page may therefore be followed by one
empty page; clients should stop when `next_offset` is null.

FastAPI rejects out-of-range query values before calling the admission
service. Authorization is evaluated for every request and the service query
continues to include the authenticated tenant scope. The event endpoint
returns the same 404 for missing and foreign-tenant admissions.


## HTTP regression coverage

The backend HTTP test suite exercises the bounded collection endpoints with an authenticated tenant principal. It checks the response envelope for an empty admission page, rejects out-of-range limits and offsets at request validation, returns 404 for an agent version outside the tenant registry, and verifies that admission-event reads do not disclose a missing or foreign admission. Unauthenticated event requests remain rejected.


### Pagination continuation boundary

The admission collection endpoints accept offsets through 100,000 and page sizes through 200. A full page at the maximum offset must terminate with `next_offset: null`, because the advertised next offset would be outside the accepted request range. A full page below that boundary advertises the next offset only when it remains within the supported range.


### SQLite event-page index

The admission ledger creates the additive index
`idx_agent_capability_admission_events_page` over
`(tenant_id, admission_id, created_at, event_id)`. This matches the bounded
event query's tenant filter and deterministic ordering, avoiding a temporary
sort for the supported page query on SQLite. The index is created with
`IF NOT EXISTS`, so existing databases gain it during normal service
initialization without rewriting admission or audit-event rows. The older
event index is retained for compatibility with existing query paths.
