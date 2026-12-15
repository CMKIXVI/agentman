# AgentMan

AgentMan is a company AI workforce platform. A company creates its workspace, selects departments, and AgentMan generates a draft hierarchy of department agents, sub-agents, atomic agents and capability bindings. The company reviews and approves generated structures before activation.

## Current working foundation

- A local Go API creates companies and generates department-specific agent hierarchies.
- Company records are persisted to a local JSON file using atomic replacement and restrictive file permissions.
- Every API request is scoped by a tenant context; cross-tenant reads are denied without revealing whether another tenant's record exists.
- Generated agents start in `draft` state at immutable version `1`; generation does not grant execution authority.
- The Go capability, registry, memory, learning and governed-evolution foundations remain provider-neutral.
- The Next.js workspace and model-routing foundations are present; their cloud authentication and persistence adapters are not required by the local Go service.

## Run the local company/workforce service

Requirements: Go 1.23 or later.

```bash
cd runtime/go
go test ./...
go run ./cmd/agentman
```

The API listens on `http://127.0.0.1:8787` by default. Data is stored in `.agentman/agentman.json` relative to the working directory. Set `AGENTMAN_DATA_FILE` to choose another path and `AGENTMAN_ADDR` to change the listen address. The default bind address is loopback-only.

The initial API uses a trusted local tenant header because it is a development adapter, not an internet-facing identity provider. Do not expose it beyond a trusted local environment or treat the header as authentication. A production identity adapter must derive tenant identity from a verified principal.

### API

- `GET /healthz` — liveness.
- `POST /v1/companies` — create a company and generate its draft workforce. Requires `X-AgentMan-Tenant` and JSON containing `name`, `slug`, and a non-empty `departments` array; `industry` is optional. The body cannot override the tenant header.
- `GET /v1/companies` — list only the current tenant's companies.
- `GET /v1/companies/{id}` — read one company belonging to the current tenant.

Example:

```bash
curl -sS http://127.0.0.1:8787/v1/companies -H 'X-AgentMan-Tenant: local-demo' -H 'Content-Type: application/json' -d '{"name":"Acme","slug":"acme","industry":"Software","departments":["Sales","Project Management","Human Resources"]}'
```

Known department templates currently include Sales, Human Resources, Project Management, Finance and Customer Support. Other department names receive a safe generic lead/coordinator draft. The generated capability names are contracts only; they are not yet executable tools.

## Web workspace

```bash
npm install
npm run dev
```

The web workspace remains under active migration to local-first persistence. Do not configure or connect Vercel or Supabase for local Go runtime development. External identity, database and deployment adapters are optional future integrations.

## Architecture and engineering

Go is the primary runtime. The local file store implements the company store contract and can be replaced by a transactional local database adapter without changing the API or workforce factory. Generated agents remain drafts until explicit approval and a later execution service enforces policies, permissions and audit.

See `docs/BUILD_PLAN.md`, `docs/HYBRID_PLATFORM_ARCHITECTURE.md`, `docs/SOURCE_FOUNDATION_AUDIT.md` and `docs/LOCAL_RUNTIME.md`.
