# AgentMan

AgentMan is the unified workspace and platform for creating, testing, operating, and improving AI agents and intelligent business applications. AgentMan is the sole product name, brand, repository identity, and canonical namespace.

## Platform foundations

The repository now contains the initial consolidated Python/FastAPI backend foundation alongside the Next.js, React, and TypeScript workspace.

Backend foundations migrated into `backend/` include:
- OIDC authentication, tenant lifecycle, authorization and audit foundations.
- Declarative agent manifests, immutable registry versions and factory operations.
- Durable execution jobs, worker dispatch and execution records.
- Evaluation profiles/runs, candidate generation and promotion controls.
- Enterprise context, context assembly, experience and learning records.
- Capability and workflow contracts, model routing and an OpenAI-compatible provider adapter.
- Encrypted tenant backup/restore and PostgreSQL ingestion/connectors.

This is a source migration in progress, not a production-readiness claim. The backend still needs dependency-closure review, complete test and schema migration, integration with the web application, CI, and security/deployment validation. Current execution boundaries and limitations remain documented in the backend and architecture notes.

## Development

Web workspace:

```bash
npm install
npm run dev
```

Backend:

```bash
cd backend
python -m pip install -e '.[dev]'
uvicorn app.main:app --reload
```

Configure OIDC, database, worker and provider settings using deployment-managed environment variables. Never commit secrets or populated environment files.

## Integration tracking

See the [consolidation checklist](docs/consolidation-checklist.md) for the durable migration status and [web/backend API contract](docs/contracts/web-api-v1.md) for the currently documented HTTP surface. The supported [workflow graph v1 contract](docs/contracts/workflow-graph-v1.md), [JSON Schema](schemas/workflow-graph-v1.schema.json), and [example](examples/workflow-graph-v1.json) define the limited trigger/tool graph accepted by the current backend validator. These documents distinguish existing foundations from unimplemented work.

## Architecture principles

- One AgentMan product identity and one authoritative registry, execution lifecycle, permission model, and audit trail.
- Contract-first integration between the web application and backend.
- Immutable agent versions and evidence-backed evaluation.
- Capability learning proposes new versions; it does not silently mutate published behavior.
- All model output and tool arguments are untrusted until validated.
- External, financial, destructive, and consequential actions require policy checks and appropriate approval.
- Agent execution must be bounded, isolated, observable, and recoverable.
- Keep provider secrets and privileged credentials server-side.
