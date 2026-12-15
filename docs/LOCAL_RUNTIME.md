# Local runtime contract

## Trust boundary

The company, workflow and capability APIs are local development services. `X-AgentMan-Tenant` is a trusted adapter input, not a credential. The default server binds to `127.0.0.1`; keep it loopback-only. Before exposing the API to a network, replace this adapter with verified identity middleware that derives the tenant from a signed principal. Request bodies cannot choose a different tenant.

## Persistence

`company.FileStore` stores tenant-partitioned companies, `workflow.FileStore` stores workflow runs, and the capability catalog stores definitions in separate local JSON documents. Writes serialize under a process-local mutex, write a mode-0600 temporary file, sync it, then atomically rename it into place. A process restart reloads the documents. These stores are suitable for a single local process, not concurrent multi-host production.

Set `AGENTMAN_DATA_DIR` to change the default `.agentman` directory. Individual paths can be overridden with `AGENTMAN_DATA_FILE`, `AGENTMAN_RUNS_FILE`, and `AGENTMAN_CAPABILITIES_FILE`.

## Capability definition catalog

The catalog stores immutable, tenant-scoped capability definitions. It validates IDs, names, supported capability types and strict three-part numeric semantic versions. Re-registering the same tenant/ID/version returns `409 Conflict`; a changed definition requires a new version. Listing is deterministic and orders versions numerically. The catalog stores metadata and contracts, not executable Go implementations; HTTP registration never executes uploaded code.

| Method | Path | Behavior |
|---|---|---|
| POST | `/v1/capabilities` | Register a definition for the request tenant |
| GET | `/v1/capabilities` | List definitions for the request tenant |
| GET | `/v1/capabilities?id={id}` | List versions for one capability |
| GET | `/v1/capabilities/{id}/{version}` | Read one exact tenant-scoped version |

## Existing HTTP contract

| Method | Path | Behavior |
|---|---|---|
| GET | `/healthz` | Liveness |
| POST | `/v1/companies` | Tenant-scoped company + workforce creation |
| GET | `/v1/companies` | Tenant-scoped listing |
| GET | `/v1/companies/{id}` | Tenant-scoped read |
| POST | `/v1/workflow-runs` | Execute a workflow for an existing company |
| GET | `/v1/workflow-runs?company_id={id}` | List tenant/company-scoped runs |
| GET | `/v1/workflow-runs/{id}` | Read a tenant-scoped run |

The company API rejects missing tenant context, tenant override attempts, malformed or unknown JSON fields, invalid slugs, empty department lists and duplicate department names. Duplicate slugs are unique within a tenant.

## Verification

Run `go test ./...` and `go vet ./...` from `runtime/go`. Catalog tests cover tenant isolation, immutable registration, restart recovery, strict version validation, numeric version ordering, missing tenant context and HTTP conflict/not-found behavior.
