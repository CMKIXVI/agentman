# Local runtime contract

## Trust boundary

The company API is a local development service. `X-AgentMan-Tenant` is a trusted adapter input, not a credential. The default server binds to `127.0.0.1`; keep it loopback-only. Before exposing the API to a network, replace this adapter with verified identity middleware that derives the tenant from a signed principal. The request body is never allowed to choose a different tenant.

## Persistence

`company.FileStore` stores a tenant-partitioned company map in a local JSON document. Writes serialize under a mutex, write a mode-0600 temporary file, sync it, then atomically rename it into place. A process restart reloads the persisted document. This is suitable for a single local process, not concurrent multi-host production. A future SQLite adapter should implement the same `company.Store` interface and use transactions plus tenant-qualified unique indexes.

## Workforce generation

Company creation validates the company slug and department list before persistence. The factory creates a department lead and its subordinate agent tree from department templates. Each generated agent has a unique identity, department ownership, parent linkage, capability contract names, version `1`, and `draft` status. Unknown departments receive a generic lead and coordinator rather than an invented executable capability catalogue.

Generation does not activate agents, execute tools, call a model provider, or mutate business records. Those operations require later policy, approval, execution, and audit services. Capability names are descriptive bindings only at this milestone.

## HTTP contract

| Method | Path | Behavior |
|---|---|---|
| GET | `/healthz` | Liveness |
| POST | `/v1/companies` | Tenant-scoped company + workforce creation |
| GET | `/v1/companies` | Tenant-scoped listing |
| GET | `/v1/companies/{id}` | Tenant-scoped read; foreign-tenant IDs return 404 |

The API rejects missing tenant context, tenant override attempts, malformed or unknown JSON fields, invalid slugs, empty department lists and duplicate department names. Duplicate slugs are unique within a tenant, not globally.

## Verification

Run `go test ./...` and `go vet ./...` from `runtime/go`. The company tests cover department generation, hierarchy linkage, draft-only defaults, restart recovery, tenant isolation, tenant-scoped uniqueness, request validation and concurrent writes.
