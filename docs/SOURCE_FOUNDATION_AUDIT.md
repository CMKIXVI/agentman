# AgentMan source foundation audit

## Purpose

This document records what was inspected in the three supplied source archives, what is suitable for direct reuse, what needs adaptation, and what must not be mistaken for a completed production subsystem. AgentMan remains the only product identity.

## 1. Go capability foundation

Measured archive contents:

- 2,746 Go source files.
- 2,735 Go files are smaller than 500 bytes.
- 11 Go files are at least 500 bytes.
- Four Go test files.
- `go test ./...` completed successfully in the supplied source tree.

The test result is not evidence that the whole capability catalogue is implemented: most generated packages have no tests and consist of tiny placeholders.

### Reusable core concepts and code

The substantive core includes:

- Versioned capability definitions with intent, input/output, verification, genome and lineage.
- Execution experience records and lessons.
- In-memory experience storage and retrieval.
- Lesson extraction.
- An in-memory versioned capability registry.
- A bounded genome evolution primitive using selection, crossover and mutation.

The first reusable Go packages are copied into `runtime/go/core`. Their current implementations are foundations, not production services. In particular:

- The registry is in-memory, not persistent.
- Memory is in-memory, not tenant-scoped or durable.
- Evolution delegates executable materialization to a supplied factory and needs stronger validation and evaluation gates.
- The lifecycle orchestration in the source is incomplete and is not wired into the AgentMan runtime.
- The thousands of generated engine files are not imported as working capabilities.

The source tree's engine and composite-engine names remain useful as a future capability taxonomy. They must be individually validated and implemented before being advertised as executable functionality.

## 2. TypeScript intelligence foundation

The inspected TypeScript application contains reusable work in:

- Model catalog and workload classification.
- Local model inventory and hardware-aware model selection.
- Workload-based model routing using compatibility, benchmark quality and health.
- Model benchmarking and promotion thresholds.
- Local model installation, update, backup and rollback lifecycle.
- An Ollama local-runtime adapter.
- Agent execution and policy examples.
- MCP discovery and tool registry patterns.
- Cognitive run timelines and structured dynamic UI rendering.

The pure model catalog and router are brought into `src/lib/intelligence`. Convex-specific persistence and scheduling are not copied as the AgentMan persistence authority. They must be adapted to Supabase and the hybrid node protocol.

The inspected local model adapter implements Ollama. Its runtime interface is extensible, but the inspected factory only constructs that one adapter. Do not represent this as a completed multi-provider offline runtime.

## 3. Python runtime foundation

Measured archive contents:

- 39 backend Python modules.
- 10,844 lines across those modules.
- 53 backend test files.
- 14 JSON schemas.
- 59 HTTP route declarations in the main API module.

Reusable design and implementation areas include:

- OIDC principal validation and tenant lifecycle.
- Exact-match, deny-by-default authorization and audit.
- Immutable agent manifests, versions, content hashes and lineage.
- Capability contracts and trusted handler registration.
- Durable execution-job state, idempotency, heartbeats and recovery.
- Cognitive run/event contracts.
- Evaluation profiles, scoring and evidence checks.
- Experience, lessons, fitness selection and candidate generation.
- Enterprise context entities, relationships, evidence and events.
- PostgreSQL catalog discovery and ingestion.
- Backup/restore and worker hardening guidance.

Important documented limits in the source:

- SQLite is the current default persistence implementation; it is not the desired multi-instance production store.
- The default provider adapter is deterministic/fake.
- Execution-backed evaluation is bounded and synchronous in the current implementation.
- Tool-enabled agent execution is denied in the initial execution path.
- There is no general-purpose multi-agent orchestrator.
- There is no production action gateway or live enterprise connector suite.
- The trusted capability worker is not a hostile-code sandbox.
- The default secret broker denies secret resolution.
- Production deployment, recovery, provider and security validation remain separate gates.

A selected group of registry, authentication, authorization, tenant-isolation, execution-job, capability-registry, cognitive-runtime and workflow tests passed when run from the backend directory. The complete test suite did not finish within the available execution window; no full-suite pass is claimed.

The inspected Python implementation has not been copied into the active GitHub runtime tree. Its contracts, route behavior and tests are being used as migration/reference evidence; the language-neutral schemas and selected backend behaviors still need to be ported into AgentMan. It is not selected as the production runtime. The target runtime is Go, with Supabase as the cloud persistence/auth foundation and a Go node for private/on-premises execution.

## 4. AgentMan repository state before this consolidation

The GitHub repository contained a Next.js conversational UI prototype and product documentation. The chat draft flow was local React state only: no authenticated company, persistent database, live model call or agent execution was connected.

The initial database migration in this change establishes the first persistent company/workforce foundation. It does not by itself complete authentication UI, provisioning workers, agent generation or production deployment.

## 5. Consolidation decisions

| Concern | AgentMan authority |
|---|---|
| Web experience | Next.js on Vercel |
| Cloud identity and business persistence | Supabase Auth + PostgreSQL |
| Company and department setup | AgentMan onboarding + Supabase RPC/schema |
| Agent/capability contracts | Versioned AgentMan contracts |
| Agent orchestration and execution | Go runtime |
| Private/on-premises execution | Go Enterprise Node |
| Model orchestration | Existing model routing concepts, adapted behind provider interfaces |
| Local/offline models | Node-side provider adapters; Ollama is the first inspected adapter |
| Learning and evolution | Governed Go capability lifecycle, with immutable candidates and evaluation |
| Dashboards and business records | Supabase-backed company data and generated dashboard definitions |

No parallel tenant authority, agent registry, execution ledger or model router should be introduced.

## 6. Safety and release gates

- Every business record and execution is tenant-scoped.
- Supabase Row Level Security is enabled for tenant-owned tables.
- Agent-generated schemas, manifests, actions and workflow definitions are validated before persistence or execution.
- Destructive, financial, external and otherwise consequential actions are policy-gated and auditable.
- Secrets are stored as opaque references and resolved only by trusted server/node components.
- On-premises nodes use outbound authenticated connections; no public inbound management port is required.
- Cloud outages must not cause an on-premises node to accept new unapproved authority.
- Candidate evolution never silently changes a published agent version.

## 7. Licensing and provenance

No root `LICENSE` file was found in the three supplied archive roots. Before public redistribution, confirm ownership and any third-party licensing obligations, and add the appropriate repository license and notices. Do not remove required third-party notices from dependencies or vendored assets.
