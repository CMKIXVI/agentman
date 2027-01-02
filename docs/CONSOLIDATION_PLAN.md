# AgentMan consolidation plan

## Product identity

AgentMan is the sole product name, repository identity, user-facing brand, and canonical namespace. AgentBox is a source repository only and must not remain a product, package, service, API, configuration, or UI identity in the consolidated system.

## Target repository

All accepted implementation, tests, schemas, operational configuration, and maintained documentation belong in `CMKIXVI/agentman`. The source repository `CMKIXVI/AgentBox` remains unchanged as migration provenance and rollback backup.

## Canonical naming

Normalize all accepted source material to AgentMan:
- Python packages, modules, imports, project metadata, CLI/service/worker names.
- TypeScript packages, workspace names, imports, API clients and UI labels.
- API route prefixes, OpenAPI metadata, schema IDs and manifest identifiers where compatibility permits.
- Environment-variable prefixes, deployment resources, container labels and workflow names.
- Documentation, examples, comments, fixtures, tests and repository links.

Do not blindly rename stable persisted identifiers or external contracts. Add explicit compatibility/migration handling where existing data or clients may depend on them.

## Consolidation boundaries

AgentMan should have one authoritative identity/authentication boundary, tenant and policy model, agent/capability registry, execution system, event/audit model, and persistence boundary. Avoid parallel copies of these services.

Preserve the existing AgentMan Next.js application and integrate the AgentBox Python/FastAPI backend behind versioned contracts. Go capability modules and other archived research are inputs for review, not assumed production runtimes.

## Migration inventory

Port and reconcile, with their tests and documentation:
1. Agent manifests, schemas, immutable version registry, lineage and factory operations.
2. OIDC identity, tenant lifecycle, authorization and policy enforcement.
3. Durable execution jobs, leases, worker, provider adapters and execution records.
4. Evaluation, evidence linkage, candidate generation, review, promotion controls and rollback.
5. Enterprise context, knowledge, experience, learning and audit records.
6. Encrypted tenant backup/restore and operational tooling.
7. CI, dependency/configuration files, deployment assets and developer documentation.
8. Relevant research and architecture material, with legacy or unsafe prototypes clearly quarantined rather than enabled.

## Security and quality gates

- Never copy secrets, credentials, private customer data, local state, or populated environment files.
- Do not enable legacy arbitrary-code execution or treat the current worker as a hostile-code sandbox.
- Keep deny-by-default authorization, tenant isolation, immutable versioning, explicit review gates and auditability.
- Preserve source provenance and review licensing before porting archived third-party material.
- Run backend, frontend, type, lint, security and integration checks; document any unavailable or unverified checks.
- Do not claim production readiness, live provider operation, general workflow interpretation, or autonomous multi-agent execution unless implemented and tested.

## Delivery sequence

1. Inventory both repositories and classify source as current implementation, design/specification, legacy prototype, generated artifact, or secret/private data.
2. Port current backend and shared contracts into AgentMan with canonical naming.
3. Integrate the AgentMan frontend with those contracts.
4. Reconcile duplicate systems and remove obsolete AgentBox-facing identities.
5. Run tests and security review; record gaps and migration notes.
6. Open a pull request for review. Do not merge into `main` until checks and review pass.
