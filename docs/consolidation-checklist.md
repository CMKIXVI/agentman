# AgentMan consolidation and integration checklist

Status is intentionally conservative: checked items are limited to foundations described in the repository; unchecked items require implementation and verification.

## Identity and repository

- [x] Use `agentman` as the frontend package identity.
- [x] Establish AgentMan as the canonical product name in the root README.
- [ ] Inventory every remaining AgentBox identifier, including environment variables, persisted values, event names, schemas, and external URLs.
- [ ] Classify each legacy identifier as internal-only, persisted, or externally consumed before renaming it.
- [ ] Add compatibility aliases and explicit migration code for persisted or externally consumed identifiers.
- [ ] Add tests proving legacy data is either migrated safely or rejected with an actionable error.
- [ ] Establish one documented canonical namespace for Python packages, Go modules, TypeScript packages, API resources, and event types.
- [ ] Verify dependency and license provenance before importing additional source trees.

## API and frontend

- [x] Document the currently described agent registry, execution, and evaluation HTTP routes in [the web/backend contract](./contracts/web-api-v1.md).
- [ ] Generate and check in a versioned OpenAPI snapshot from the actual FastAPI application.
- [x] Document the verified workflow artifact, run, resume, reconciliation, event, and capability admission routes in the web/backend contract.
- [ ] Generate or maintain typed frontend request/response definitions from that contract.
- [x] Add a narrow same-origin Next.js validation proxy with fixed backend route, bearer forwarding, request/response limits, timeout, and safe error mapping (frontend OIDC token acquisition remains outstanding).
- [x] Add runtime tests for the browser validation-response parser and run them in the frontend CI job.
- [x] Bound streamed proxy responses and request bodies, validate content-length syntax, and cap forwarded bearer-header size.
- [ ] Add a reusable server-side backend client for the remaining workflow and agent routes.
- [ ] Add configuration validation for the backend origin and reject unsafe production defaults.
- [ ] Replace local-only agent draft persistence claims with explicit draft-versus-server-persisted states.
- [ ] Connect agent validation and creation to the documented registry endpoints.
- [ ] Connect execution creation and execution polling using idempotency keys.
- [ ] Surface authorization, validation, timeout, and provider-unavailable states distinctly.
- [ ] Add frontend contract tests against a deterministic backend fixture (the repository still has no frontend test runner configured).
- [ ] Remove prototype copy only after the corresponding backend action is genuinely connected.

## Workflow and capability runtime

- [ ] Inventory existing workflow schemas, runtime modules, recovery logic, and tests before designing new endpoints.
- [x] Define the v1 workflow graph contract for linear trigger/tool nodes, pinned capability references, object inputs, and success edges; publish JSON Schema and backend validation tests. Branching, joins, loops, parallelism, and approvals remain explicitly unsupported.
- [x] Reject non-finite numbers, non-string object keys, non-JSON values, and excessive nesting before workflow artifacts are canonicalized or persisted; add focused regression cases.
- [ ] Validate workflow graphs for missing references, cycles where disallowed, unreachable nodes, and incompatible ports.
- [ ] Implement a deterministic workflow interpreter with bounded execution and persisted step state.
- [ ] Add pause, resume, cancellation, retry, timeout, and recovery semantics.
- [x] Expose workflow artifact registration/version retrieval, execution, resume/reconciliation, and run-inspection APIs in the FastAPI service (see [web/backend contract](./contracts/web-api-v1.md)).
- [x] Add an authorization-protected structural workflow validation endpoint; it does not resolve capability pins or persist drafts.
- [ ] Add a server-backed draft/publish lifecycle API; do not treat local editor state as persisted.
- [x] Add a local visual draft editor for ordered trigger/tool steps with capability ID/version fields and JSON preview; it is explicitly not a graph-contract-complete editor and does not publish or execute.
- [x] Align the local editor JSON field names and sequential success edges with the canonical v1 graph contract; add client-side draft checks.
- [x] Add a client-side runtime parser for validation responses and a bounded client timeout; malformed responses never set the validated state.
- [x] Connect the editor's validation action to the same-origin validation proxy; it fails closed until the frontend supplies an OIDC bearer token.
- [x] Parse validation responses at runtime, apply a client timeout, and add response-schema examples plus backend conformance tests (execution pending).
- [ ] Connect registration and immutable version retrieval to the editor.
- [ ] Build graph editing for supported edges and expose only node semantics implemented and tested by the interpreter.
- [ ] Add end-to-end tests that create a graph, validate it, execute it, and inspect step outcomes.
- [ ] Add frontend OIDC session/token integration before enabling authenticated editor actions.
- [ ] Ensure every capability invocation resolves only to a reviewed server-side handler, never a model-supplied import path.

## YNDRA integration

- [ ] Reconfirm the exact YNDRA source revision and module license from an authoritative source archive; public search on 2027-01-02 did not identify a matching Go project.
- [ ] Map YNDRA capability, memory, experience, evaluation, and evolution concepts to AgentMan contracts.
- [ ] Define a versioned Go-to-AgentMan boundary and explicit error/status mapping.
- [ ] Define tenant and principal context propagation without forwarding browser-controlled identity claims.
- [ ] Define deadlines, cancellation, payload limits, and retry/idempotency behavior at the boundary.
- [ ] Add compatibility tests for capability schema and version translation.
- [ ] Keep learning/evolution proposals separate from promotion and deployment authority.
- [ ] Require evaluation evidence and policy approval before promoting evolved capability versions.
- [ ] Add integration tests for execute, record experience, propose candidate, evaluate, and reject/promote flows.

## Verification and release

- [x] Add a CI workflow foundation to the migration branch.
- [ ] Run backend dependency installation, lint, and the complete pytest suite.
- [ ] Run frontend install, typecheck, and production build with a reproducible lockfile.
- [x] Add a dedicated Go CI job for the AgentMan-owned learning boundary with gofmt, unit, race, and vet checks; upstream YNDRA conformance remains pending.
- [ ] Add API and workflow integration tests to CI; the Go boundary's unit/race/vet checks are now wired, but no upstream YNDRA integration exists.
- [x] Add focused backend unit coverage for workflow graph shape, malformed references, unsupported node semantics, reachability, cycles, and graph limits (execution of this new suite is still pending).
- [ ] Review authentication, tenant isolation, secret handling, audit coverage, and execution isolation.
- [ ] Verify deployment configuration and migrations in a disposable environment.
- [ ] Publish a reviewed migration note covering breaking changes and rollback.
- [ ] Keep the consolidation PR in draft until the required checks and security review are complete.

## Evidence discipline

A checkbox means the repository contains the stated artifact or foundation; it does not imply production readiness. Every completed implementation item must link to its tests or commit and record the exact checks run. Do not mark an item complete based only on a design note or a successful source-tree inspection.

### Validation boundary hardening (2026-12-26)

- [x] Reject unknown fields in browser validation responses and error details; cover both cases in Node contract tests.
- [x] Require the exact `application/json` media type (parameters permitted) at the validation proxy.
- [x] Reject a declared request `Content-Length` that differs from the streamed byte count.
- [ ] Execute `npm run test:contracts`, `npm run typecheck`, and `npm run build` in CI and record successful run URLs before treating this slice as verified.

### Shared HTTP length parsing (2026-12-26)

- [x] Centralize canonical decimal `Content-Length` parsing for the workflow validation proxy; distinguish absent, valid, and invalid values.
- [x] Add Node contract tests for zero, positive, padded, signed, fractional, malformed, duplicate-looking, and unsafe-integer values.
- [x] Release the inbound request stream reader lock after bounded body collection.
- [x] Reject upstream responses whose declared `Content-Length` differs from the number of bytes consumed; cover matching, mismatching, absent, invalid, and unsafe actual byte counts.
- [ ] Verify proxy behavior and all frontend checks in GitHub Actions before marking this slice fully verified.


### Migration-branch verification wiring (2026-12-26)

- [x] Trigger the existing backend and frontend CI jobs on pushes to `migration/agentbox-to-agentman`, not only the default branch names and pull requests.
- [x] Validate successful and invalid live `/v1/workflows/validate` response payloads against the published v1 JSON Schema in backend API tests.
- [ ] Confirm the migration-branch push produced both CI jobs and record their final results; a configured trigger is not evidence of a passing run.


### Workflow validation authorization coverage (2026-12-26)

- [x] Exercise deny-by-default behavior with an empty policy set and with mismatched grants.
- [x] Verify a missing workflow ID is authorized against the non-privileged `workflow-draft` resource, not a wildcard.
- [x] Exercise capability, action, principal, tenant, and resource mismatches at the HTTP boundary.
- [x] Exercise inactive, invalid-effect, expired, future-dated, and malformed-temporal grants.
- [x] Verify an explicit deny overrides a matching allow for workflow validation.
- [x] Verify the validation request envelope rejects unknown properties.
- [x] Verify invalid drafts remain non-persistent after validation.
- [ ] Execute the focused pytest module and full backend CI; source-level test additions are not passing-test evidence.

### Active tenant enforcement regression coverage (2026-12-26)

- [x] Verify workflow validation rejects an authenticated principal with no tenant claim (`missing_tenant`).
- [x] Verify a tenant claim for an unprovisioned tenant is rejected (`tenant_not_provisioned`).
- [x] Verify suspended and decommissioned tenants cannot use workflow validation (`tenant_inactive`).
- [ ] Execute the focused pytest module and record the CI run before treating these authorization regressions as verified.


### Backend origin configuration hardening (2026-12-26)

- [x] Centralize backend origin parsing in a server-only utility; reject credentials, non-HTTP(S) schemes, path/query/fragment components, and non-HTTPS production origins.
- [x] Keep the loopback fallback development-only; test and production require explicit configuration.
- [x] Add Node contract tests for valid canonical origins, missing configuration, malformed URLs, credentials, path injection, query/fragment injection, and production transport policy.
- [ ] Execute `npm run test:contracts`, `npm run typecheck`, and `npm run build`; record the resulting Actions run before treating this slice as verified.


### Workflow registry same-origin integration (2026-12-26)

- [x] Add a bounded same-origin proxy for tenant-scoped workflow listing and immutable workflow registration; preserve caller bearer identity and fixed backend paths.
- [x] Add an immutable workflow-version retrieval proxy with encoded path segments and bounded identifiers.
- [x] Share request/response byte limits, content-length verification, JSON media-type checks, redirect rejection, and upstream timeout across registry proxy operations.
- [x] Add focused contract tests for canonical pagination and declared-length consistency.
- [ ] Connect the editor's Save/Register action only after OIDC token acquisition is implemented; do not imply local drafts are persisted.
- [ ] Execute frontend contract tests, TypeScript typecheck, and production build; record CI run URLs.


### Workflow execution proxy integration (2026-12-26)

- [x] Add same-origin idempotent workflow run creation forwarding with bounded key syntax and explicit company scope.
- [x] Add same-origin tenant-scoped run retrieval and append-only event retrieval routes.
- [x] Validate run/resource path identifiers and event/pagination limits before forwarding.
- [x] Preserve bearer identity, backend authorization, fixed upstream paths, response limits, timeout, and no-store behavior.
- [x] Add contract tests for pagination bounds, idempotency-key syntax, resource identifiers, and byte-length consistency.
- [ ] Connect editor controls to registration and run routes only after a verified OIDC token provider is available.
- [ ] Execute Node contract tests, TypeScript typecheck, and Next.js production build; record actual CI results.


### Workflow proxy identity-header integrity (2026-12-27)

- [x] Centralize upstream header construction and make the caller bearer authorization authoritative after extension-header processing.
- [x] Restrict optional upstream headers to a validated idempotency key; reject host, forwarding, and authorization overrides before network access.
- [x] Add contract tests for authorization override attempts, routing-header injection, malformed idempotency keys, and invalid bearer values.
- [x] Document the protected identity-header contract.
- [ ] Execute `npm run test:contracts`, `npm run typecheck`, and `npm run build`; record completed CI run URLs before treating this slice as verified.


### Workflow run tenant-scope boundary (2026-12-27)

- [x] Apply the shared resource-identifier policy to `company_id` on run creation, run retrieval, and event retrieval before forwarding.
- [x] Build run-detail paths with the shared v1 workflow path builder instead of manual string interpolation.
- [x] Reject unsafe run IDs and company IDs at the event route boundary; encode scope and pagination query parameters with `URLSearchParams`.
- [x] Exercise literal newline, tab, NUL, and DEL bytes in the workflow path builder regression suite.
- [ ] Execute the frontend contract suite, TypeScript typecheck, and production build; record completed CI results before treating this change as verified.


### Workflow proxy contract-test isolation (2026-12-27)

- [x] Extract pure bearer/header, identifier, idempotency, and pagination guards into a framework-independent TypeScript module.
- [x] Keep the Next.js proxy importing and re-exporting the same guard functions so route call sites remain compatible.
- [x] Point Node contract tests directly at the pure module, avoiding runtime resolution of `next/server` in a unit test that does not need Next.js.
- [ ] Confirm the next frontend Actions run passes the complete contract suite, then proceed to typecheck and build.
- [ ] Resolve the independently observed backend Ruff failure (53 existing lint findings, including import ordering and unused test variables) before treating backend CI as green.


### CI findings and workspace parse repair (2026-12-27)

- [x] Separate pure workflow guards from the Next.js proxy; GitHub Actions run 183 reports 46/46 frontend contract tests passing.
- [x] Correct the malformed nested conditional in the workspace section that prevented `tsc --noEmit` from parsing `src/app/page.tsx`.
- [ ] Confirm the follow-up Actions run completes typecheck and production build after the page fix.
- [ ] Resolve the 44 Ruff findings reported by the backend lint job; pytest was skipped because lint failed first.


### Workflow registration type narrowing (2026-12-27)

- [x] Correct the workflow registry POST handler to narrow the untrusted JSON body to a non-null, non-array object before checking its `definition` property.
- [x] Keep the definition itself constrained to a non-null JSON object before forwarding to the backend.
- [ ] Confirm the next Actions run passes TypeScript typechecking and the production build; address any additional compiler findings.


### Backend lint correctness fixes (2026-12-27)

- [x] Capture the department identifier as a default argument in recursive company-role traversal so each generated role remains bound to its department.
- [x] Remove unused company-factory and admission-service bindings while retaining lifecycle resolution and registry existence checks.
- [x] Replace the broad `Exception` assertion in the agent-factory tenant-isolation test with the registry's specific `AgentNotFoundError` contract.
- [ ] Re-run Ruff and the complete pytest suite; other lint findings remain and may still block backend tests.


### Frontend CI recovery (2026-12-27)

- [x] GitHub Actions runs 194 and 198 passed all 46 Node workflow contract tests.
- [x] Runs 194 and 198 passed `tsc --noEmit` after correcting the workspace JSX conditional and narrowing the workflow registration request envelope.
- [x] Runs 194 and 198 completed the Next.js production build successfully.
- [ ] Backend CI remains blocked at Ruff: the latest completed lint log reports 44 findings, so pytest is skipped until lint is clean.


### Company hierarchy input contract (2026-12-27)

- [x] Normalize department labels once before deriving persisted tenant-stable entity and relationship IDs.
- [x] Reject non-string, blank, overlong, and slug-invalid department labels with the domain validation error rather than leaking a generic `ValueError`.
- [x] Detect collisions after slug normalization so distinct display labels cannot silently map to the same persisted department identity.
- [x] Preserve trimmed display labels while using canonical slugs for stable identifiers.
- [x] Add focused tests for malformed collections, invalid labels, slug collisions, trimming, and the 30-department boundary.
- [ ] Run focused backend pytest and Ruff; source-level regression coverage is not execution evidence.


### Company factory boundary normalization (2026-12-27)

- [x] Reject non-object company hierarchy payloads before reading fields or touching persistence.
- [x] Validate tenant identity as a non-empty bounded string before database access.
- [x] Centralize company display-name trimming and stable slug derivation without changing the persisted company:<slug> identifier format.
- [x] Centralize optional industry type/length validation and trimming.
- [x] Add regression cases for malformed payload envelopes, tenant identifiers, company names, industry labels, and legacy-compatible slug derivation.
- [ ] Run focused company-factory pytest and Ruff; committed regression cases are not execution evidence.


### Capability admission input boundary (2026-12-27)

- [x] Centralize bounded, non-empty identity validation for tenant, agent, capability, version, actor, and admission identifiers at admission operations.
- [x] Validate list and execution-resolution scopes before SQL queries or registry lookups.
- [x] Reject blank/non-string revocation reasons and persist only the trimmed reason.
- [x] Preserve existing identity strings byte-for-byte; validation does not rename persisted identifiers.
- [x] Add focused tests for 256-character identity limits, invalid types, blank values, identifier compatibility, and 512-character revocation reasons.
- [ ] Run focused admission pytest and Ruff; committed regression tests are not execution evidence.


### Capability admission collection bounds (2026-12-27)

- [x] Add opt-in bounded admission listing with validated limit/offset and deterministic ordering; preserve the existing list method for internal compatibility.
- [x] Add opt-in bounded append-only event listing with deterministic timestamp/event-ID ordering and identical not-found behavior for missing and foreign-tenant admissions.
- [x] Repeat the tenant predicate in the revocation UPDATE statement, not only in its preceding SELECT.
- [x] Add focused SQLite-backed tests for page boundaries, stable pagination, tenant isolation, foreign-tenant event reads, and revocation scope.
- [x] Document the compatibility path and recommended bounded methods in the v1 admission contract.
- [ ] Run focused pytest, Ruff, and the full backend CI workflow; committed test coverage is not execution evidence.


### Capability admission HTTP pagination (2026-12-27)

- [x] Expose bounded admission listing through the existing tenant-authorized FastAPI route using `list_page`.
- [x] Expose bounded append-only event listing through the existing tenant-authorized FastAPI route using `events_page`.
- [x] Constrain HTTP `limit` and `offset` query parameters before service invocation.
- [x] Return stable pagination metadata (`items`, `limit`, `offset`, `next_offset`) without returning an unbounded total count.
- [x] Document the HTTP query and response contract, including the empty-page termination rule.
- [ ] Add HTTP-level tests for defaults, bounds, tenant authorization, page metadata, and missing/foreign admission equivalence.
- [ ] Run focused backend pytest and Ruff; route implementation and committed test definitions are not execution evidence.


### Capability admission HTTP regression coverage (2026-12-27)

- [x] Add FastAPI TestClient coverage for the tenant-scoped admission collection response envelope.
- [x] Reject invalid limit and offset query values at the HTTP boundary for admission and event collections.
- [x] Verify an agent version absent from the authenticated tenant registry returns 404 before admission data is listed.
- [x] Verify missing/foreign admission event reads return the non-disclosing 404 contract.
- [x] Verify admission event collection requests require an authenticated active tenant.
- [ ] Execute the focused API and service pagination test modules and record completed CI results; committed test definitions are not passing-test evidence.


### Admission pagination continuation boundary (2026-12-27)

- [x] Prevent a full page at the maximum accepted offset from advertising a continuation offset that the API itself rejects.
- [x] Apply the same continuation rule to admission and append-only event collections.
- [x] Add parameterized HTTP regression cases for ordinary pages, exact-boundary pages, maximum-offset pages, and short final pages.
- [ ] Run focused admission API tests and backend Ruff/pytest in CI; source changes and test definitions are not execution evidence.


### Admission event pagination query plan (2026-12-27)

- [x] Add an additive SQLite index matching tenant-scoped event pagination and its deterministic `created_at,event_id` ordering.
- [x] Keep the previous event index and all persisted rows; the new index is created with `IF NOT EXISTS` during normal initialization.
- [x] Add regression tests for index column order, query-plan use without a temporary sort, and upgrade of an existing database without event loss.
- [ ] Run the focused pagination tests and Ruff in CI; committed query-plan assertions are not execution evidence.



### Workflow capability admission binding (2026-12-27)

- [x] Add an optional, validated root-level `agent_ref` pin to workflow definitions; preserve validation compatibility for legacy workflow artifacts that omit it.
- [x] Resolve supplied agent references against the authenticated tenant's immutable agent registry during workflow registration.
- [x] Require tool-workflow execution to provide an immutable `agent_id@semver` pin before trusted actions are registered.
- [x] Resolve the exact tenant-scoped approved admission for the pinned agent and capability on every workflow action invocation.
- [x] Derive the queued handler tuple and artifact hashes from the approved admission, then include admission and immutable artifact evidence in the durable job payload.
- [x] Pass the workflow agent pin through direct execution, resume, and recovery paths; avoid capturing the first workflow's agent in a shared capability action closure.
- [x] Add workflow-contract tests for valid, malformed, explicit-null, and legacy-absent agent references plus recovery-context tests.
- [ ] Add end-to-end tests proving unapproved, revoked, hash-drifted, and handler-drifted admissions cannot enqueue workflow jobs.
- [x] Re-resolve the exact tenant-scoped admission in the worker after claim/start and before handler dispatch; compare admission ID, agent/capability hashes, workload kind, and trusted handler tuple against the durable job.
- [ ] Close or explicitly constrain revocation racing after the worker's final admission lookup while a handler is already running; consequential handlers must enforce downstream authorization and idempotency.
- [ ] Run focused workflow/admission pytest, Ruff, and full backend CI; committed tests are not execution evidence.


### Worker admission dispatch enforcement (2026-12-27)

- [x] Verify the worker re-resolves an admitted capability after job claim/start and before handler invocation.
- [x] Add ten parameterized regression cases covering tampered admission ID, agent ID/version/hash, capability ID/version/hash, workload hash, and trusted handler ID/version.
- [x] Document that queued revocation or binding drift fails before dispatch.
- [x] Document the remaining in-flight race: a revocation after final lookup cannot roll back an already-running external side effect; consequential handlers require downstream authorization and idempotency.
- [ ] Run focused worker pytest, Ruff, and the complete backend suite; test definitions and source readback are not execution evidence.


### Isolated capability cancellation propagation (2026-12-27)

- [x] Poll the durable worker cancellation signal while an isolated capability handler is running, without weakening the existing hard execution deadline.
- [x] Terminate and reap the child process when cancellation is observed; allow the worker's existing cancellation finalizer to record the terminal state.
- [x] Add a focused regression test using a delayed cancellation signal and a deliberately slow importable handler.
- [x] Clarify that cancellation stops local execution after observation but cannot roll back external effects already accepted downstream.
- [ ] Run the focused worker test, Ruff, and complete backend pytest in GitHub Actions; committed test definitions are not execution evidence.


### Backend Ruff recovery slice (2026-12-27)

- [x] Replace mutable capability lifecycle state with an immutable set.
- [x] Normalize collection ABC imports across admission, candidate promotion, capability lifecycle/registry, lesson governance, and worker modules.
- [x] Correct mapping membership, model alias suffix handling, cognitive evidence condition structure, and tenant-backup integer range validation.
- [x] Use type errors for invalid object/numeric/boolean types in learning and capability worker payload boundaries.
- [x] Remove redundant UTF-8 codec arguments where the default encoding is already UTF-8.
- [x] Clarify that cancellation polling interrupts isolated capability processes, not synchronous provider calls.
- [ ] Re-run Ruff and backend pytest after this lint-correction push; earlier run #315 reported 43 findings and skipped pytest.


### Durable worker cancellation integration (2026-12-27)

- [x] Add a worker-level regression that requests cancellation after a durable job enters `running`.
- [x] Assert isolated handler termination leads to the terminal `cancelled` state.
- [x] Assert append-only job events record both cancellation-request and termination-confirmed transitions.
- [ ] Execute the focused worker test and full backend CI; source changes are not passing-test evidence.


### Durable cancellation/completion race (2026-12-27)

- [x] Serialize worker completion and cancellation in the durable-job transaction; a previously committed cancellation request wins and suppresses result publication.
- [x] Record the terminal cancellation transition with the `cancellation_won_completion_race` reason code.
- [x] Add a deterministic regression test for cancellation committed immediately before worker completion.
- [ ] Execute focused worker/job tests, Ruff, and full backend pytest; committed regression coverage is not passing-test evidence.


### Durable cancellation recovery closure (2026-12-27)

- [x] Finalize cancellation of a still-queued job atomically before any worker can claim it.
- [x] Include expired `cancel_requested` leases in recovery and move them to terminal `cancelled` with a distinct audit reason.
- [x] Clear the expired worker lease/fencing token and suppress any result when recovery finalizes cancellation.
- [x] Preserve ambiguous-outcome failure for expired running jobs that were not cancelled; do not blindly retry possible side effects.
- [x] Add regression coverage for queued cancellation, abandoned cancellation recovery, stale-worker completion rejection, and recovery idempotency.
- [ ] Execute the focused execution-job/worker tests, Ruff, and complete backend CI; committed test definitions are not execution evidence.
- [ ] Retain downstream idempotency and authorization for external side effects because lease expiry cannot prove a partitioned process has physically stopped.


### Cancellation precedence across terminal races (2026-12-27)

- [x] Make a queued cancellation terminal in the cancellation transaction so it cannot remain pending without a worker.
- [x] Finalize an expired `cancel_requested` lease as cancelled and clear its lease token to fence stale workers.
- [x] Make a worker failure honor an earlier committed cancellation instead of overwriting it with `failed`.
- [x] Cover queued cancellation, expired cancellation recovery, stale completion/failure rejection, recovery idempotency, and cancellation-versus-failure ordering.
- [ ] Run focused execution-job/worker pytest, Ruff, and full backend CI; source-level regression tests are not passing-test evidence.
- [ ] Validate downstream idempotency for handlers with external effects; local lease fencing cannot reverse an operation accepted by another service.


### Backend Ruff recovery — run 361 findings (2026-12-27)

- [x] Remove redundant string replacement before Python's ISO-8601 parser; supported Python accepts the UTC Z designator directly.
- [x] Keep broad exception containment only at explicit isolation boundaries: child-process handler serialization, per-run recovery, and durable workflow failure recording; annotate each intentional boundary with its reason.
- [x] Use TypeError for a non-object recovery context.
- [x] Move Iterator and Callable to collections.abc and normalize the workflow artifact registry import block.
- [x] Normalize test imports in admission API, authentication, candidate-generation API, execution API, and workflow-validation API modules; promote candidate validation import to module scope.
- [ ] Re-run Ruff and backend pytest after this correction; run 361 reported 29 Ruff findings and skipped pytest, so these edits are not yet verified.


### Backend Ruff follow-up — run 374 (2026-12-27)

- [x] Apply a second targeted import-normalization pass to service modules and API/test modules identified by the run 374 lint log.
- [x] Replace the mutable Query(default=[]) endpoint declaration with an Annotated Query parameter and an explicit empty default.
- [x] Simplify the single-exception AdmissionConflict handler and retain the existing HTTP 409 contract.
- [ ] Re-run Ruff and pytest against the latest branch head; run 374 checked out an earlier push while later import corrections were still being committed.


### Backend Ruff final import-order correction (2026-12-27)

- [x] Apply the exact Ruff/isort ordering for JSON Schema imports and the capability/experiment service import groups in the API composition root.
- [x] Replace the lesson-recall mutable list default with an optional annotated query parameter and normalize absence to an empty tag list inside the handler.
- [ ] Confirm a fresh CI run reports Ruff clean and proceeds to pytest; run 402 found one remaining API import-order issue and skipped pytest.


### Backend Ruff API composition ordering follow-up (2026-12-27)

- [x] Move candidate-promotion imports ahead of capability modules and place experiment-comparison imports after evaluation imports, matching Ruff's exact module ordering.
- [x] Preserve the split JSON Schema imports and optional lesson-tag query default introduced in the preceding correction.
- [ ] Re-run Ruff and backend pytest against the commit containing this final ordering correction; run 405 still checked the prior API import order and skipped pytest.



### Cancellation ownership and audit invariants (2026-12-27)

- [x] Verify repeated cancellation of a running job preserves the first actor/timestamp and appends no duplicate transition.
- [x] Verify a foreign tenant cannot cancel or distinguish another tenant's job from a missing job.
- [x] Verify only the active lease owner/token can confirm termination while a lease exists.
- [x] Verify successful terminal results and event histories cannot be rewritten by late cancellation.
- [x] Verify SQLite event-ledger UPDATE and DELETE triggers reject mutation with the precise integrity error.
- [x] Document the distinction between supervisor confirmation after lease expiry and proof that a partitioned process has stopped.
- [ ] Run the focused worker/job regression module, Ruff, and full backend pytest; source-level test definitions are not passing-test evidence.
- [ ] Preserve equivalent transactional and append-only guarantees when replacing the single-instance SQLite store with shared multi-instance persistence.


### Durable-job idempotency principal isolation (2026-12-27)

- [x] Include authenticated subject ID and principal type in the canonical durable-job request fingerprint while retaining tenant-scoped hashed idempotency keys.
- [x] Preserve same-principal identical-request replay behavior.
- [x] Reject reuse of the same tenant key by a different subject or principal type.
- [x] Add focused regression tests for replay stability and cross-principal conflict.
- [ ] Run the focused worker tests, Ruff, and full backend suite in CI; source changes are not passing-test evidence.

- [x] Preserve pre-change idempotency retries only when persisted subject and principal type match; add legacy-record replay and cross-principal rejection tests.


### Repository access and verification checkpoint (2027-01-02)

- [x] Reconfirm the named migration branch and open PR before edits; branch-scoped Contents reads and writes succeeded in the 2027-01-02 automation run.
- [ ] Retrieve and compare the exact PR head SHA with the branch head before source-code edits; the current connector search exposed PR state and branch name but not the PR head SHA.
- [ ] After exact PR-head comparison is available, resume source implementation with the highest-priority end-to-end gap: authenticated workflow registration, immutable version retrieval, run creation and event inspection from the visual editor.
- [ ] Record actual CI run results for backend Ruff/pytest and frontend contract/typecheck/build checks; existing checklist entries explicitly distinguish source changes from executed verification.
- [ ] Confirm the YNDRA source revision and license before implementing the Go boundary; keep learning proposals separate from evaluation and promotion authority.


### Workflow run idempotency principal binding (2027-01-02)

- [x] Include the authenticated workflow run subject in the canonical idempotency request fingerprint so a different subject cannot replay another subject's run under the same tenant/company key.
- [x] Return a conflict message that identifies both changed request input and principal binding as idempotency mismatches without disclosing the prior run.
- [ ] Add a focused regression proving same-subject identical replay remains stable and cross-subject reuse conflicts; execute it with the workflow runtime suite.
- [ ] Run Ruff and the complete backend pytest suite; no local backend execution environment was available in this run.


### Workflow run idempotency regression suite (2027-01-02)

- [x] Add a focused runtime test module covering same-principal replay, cross-principal conflict, changed-input conflict, company/tenant key scoping, invalid subject rejection, idempotency-key length and oversized input.
- [ ] Execute `pytest tests/test_workflow_runtime_idempotency.py` and `ruff check app tests` from `backend/`; source-level test definitions are not execution evidence.


### Visual workflow studio runtime handoff (2027-01-02)

- [x] Add an explicit registration action after server-side workflow validation; keep draft validation and immutable registration as separate states.
- [x] Add a tenant/company-scoped run form with JSON-object input validation and a distinct execution action.
- [x] Forward run creation through the authenticated same-origin workflow API and require the server-issued run identifier before showing a run reference.
- [x] Add explicit event refresh through the existing company-scoped workflow run events proxy.
- [x] Preserve the same idempotency key when a run request has an ambiguous network outcome; reset the intent key when company or input changes.
- [x] Preserve generated `company:<slug>` identifiers in the frontend company-ID validation boundary.
- [x] Add unit coverage for company identifier safety and JSON object run-input parsing.
- [ ] Execute frontend contract tests, TypeScript typecheck and production build against this commit.
- [ ] Add authenticated browser-level coverage for registration, run creation, ambiguous retry and event inspection; current unit tests cover input boundaries only.
- [ ] Add live event polling/subscription only after defining backoff, cancellation and authorization refresh behavior.


### Workflow studio request hardening follow-up (2027-01-02)

- [x] Check the 64 KiB editor input limit before JSON parsing, avoiding unnecessary parse work on oversized pasted input.
- [x] Validate run IDs before interpolating them into same-origin event routes.
- [x] Validate event collection shape and cap the rendered snapshot at 200 object records.
- [x] Clear stale run identifiers, event snapshots and retry keys whenever the workflow definition or run scope/input changes.
- [x] Keep an ambiguous retry key stable only while the company and input intent remain unchanged.
- [ ] Confirm the latest frontend CI run passes after the new studio changes.
- [ ] Confirm backend Ruff is clean after the import-order and nested-context fixes below.

### Backend CI lint recovery (2027-01-02)

- [x] Inspect failed AgentMan CI run 53240722660 rather than treating the backend failure as an unexplained infrastructure issue.
- [x] Move the experiment-comparison import group to the Ruff-required position in the backend composition root.
- [x] Combine nested SQLite connection and pytest exception contexts in the append-only worker ledger tests.
- [ ] Confirm a new backend Ruff run succeeds and proceeds to pytest; the corrective commits are pushed but their CI result is pending.


### Workflow events response-shape correction (2027-01-02)

- [x] Inspect the backend event route and align the studio parser with its actual `{items, count}` response envelope instead of assuming a bare array.
- [x] Require the envelope count to match the returned item count when the envelope form is used.
- [x] Preserve bounded array compatibility for test fixtures and older proxy consumers.
- [x] Add regression cases for valid and inconsistent pagination envelopes.
- [x] Run the focused Node test module against a local copy of the workflow run-input helper and test file: 6 tests passed.
- [ ] Confirm the full frontend CI workflow (contract suite, typecheck and build) passes at the latest PR head.
- [ ] Confirm backend Ruff and pytest pass after the lint corrections; CI is still running.


### Workflow editor boundary regression expansion (2027-01-02)

- [x] Cover empty, uppercase and whitespace company identifiers.
- [x] Cover UTF-8 byte-size accounting with multibyte input, not only ASCII payloads.
- [x] Cover empty event pages and malformed pagination envelope members.
- [x] Re-run the focused local Node suite after expansion: 9 tests passed.
- [ ] Confirm GitHub Actions at the final branch head, including backend Ruff/pytest and frontend contract/typecheck/build.


### Backend import-order final correction (2027-01-02)

- [x] Inspect the subsequent Ruff output from run 53240878907; the first import move still left experiment-comparison ahead of experience.
- [x] Place experiment-comparison after experience, matching the Ruff-suggested module order.
- [ ] Verify the new CI run after commit 5453b71f reports Ruff clean and proceeds to pytest.


### Workflow event page parser hardening (2027-01-02)

- [x] Reject sparse JavaScript event arrays; indexed validation now rejects missing slots rather than allowing `Array#some` to skip them.
- [x] Return a fresh dense event collection while preserving each validated event record.
- [x] Cover sparse first/middle slots, primitive and array records, empty pages, the 200-record boundary, malformed pagination counts, and valid opaque run identifiers.
- [x] Cover company identifier lower/upper bounds, URL delimiters, Unicode lookalikes, nested JSON input, trailing tokens, and the inclusive 64 KiB UTF-8 boundary.
- [ ] Execute the focused Node contract suite, frontend typecheck, and production build against this exact branch head; source changes alone are not passing-test evidence.



### YNDRA Go boundary and provenance gate (2027-01-02)

- [x] Define an AgentMan-owned Go adapter boundary for experience recording and candidate proposals without assuming an unverified upstream package API.
- [x] Specify server-owned tenant/principal context, deadlines, cancellation, payload bounds, idempotency, and stable error mapping.
- [x] Keep candidate generation separate from evaluation, promotion authority, and immutable capability publication.
- [x] Require an exact upstream repository, immutable revision, module path, SPDX license, and source-integrity record before importing YNDRA.
- [ ] Identify and verify the authoritative YNDRA source repository/revision and license; public search did not establish a matching upstream Go project.
- [ ] Inspect the existing AgentMan Go module layout and implement the adapter against verified package contracts.
- [ ] Add fake-adapter contract tests and upstream conformance tests after provenance is pinned.
- [ ] Execute Go formatting, unit tests, race tests, and static analysis after implementation.



### AgentMan-owned Go learning boundary (2027-01-02)

- [x] Add a standalone Go module at `integrations/learning-go` with no unverified upstream dependency.
- [x] Define server-owned tenant/principal/trace/idempotency context and require Go `context.Context` propagation for adapter calls.
- [x] Define JSON-compatible experience and candidate proposal contracts; omit promotion from the adapter interface.
- [x] Enforce bounded identity syntax, non-empty evidence, duplicate-evidence rejection, JSON payload validity, and a 64 KiB payload cap.
- [x] Add Go unit tests for missing/unsafe context fields, canonical legacy company IDs, malformed payloads, payload size, evidence count, duplicate evidence, and promotion separation.
- [x] Verify the module in GitHub Actions: Go formatting, unit tests, race tests, and `go vet` all passed in run 53259305571.
- [ ] Map this internal contract to the authoritative YNDRA source only after upstream repository, immutable revision, module path, and SPDX license are verified.

### Go learning contract boundary regressions (2027-01-02)

- [x] Expand Go contract tests to 20 test functions covering server context, legacy-compatible company tenant IDs, unsafe identifiers, exact identity and payload boundaries, JSON serialization, evidence limits, and promotion separation.
- [x] Verify the standalone module with `go test ./...`, `go test -race ./...`, and `go vet ./...` using Go 1.23.2; all passed locally.
- [ ] Add the module to repository CI after agreeing the supported Go toolchain and runner setup.

### Go learning boundary CI wiring (2027-01-02)

- [x] Add a dedicated GitHub Actions job using Go 1.23.x for the standalone learning contract.
- [x] Run gofmt cleanliness, unit tests, race tests, and go vet in CI.
- [ ] Confirm the new Go job passes at the latest migration-branch head.
- [ ] Keep upstream YNDRA conformance tests disabled until provenance is verified.


### Backend collection failure repair (2027-01-02)

- [x] Inspect backend CI run 53259305571: Ruff passed, but pytest collection failed because the cognitive context snapshot schema was absent and the OIDC test provider module was missing.
- [x] Add `schemas/cognitive-context-snapshot-v1.schema.json` matching the context assembly packet's entity, relationship, evidence, and policy fields.
- [x] Add schema contract tests for required fields, strict additional-property rejection, policy privacy flags, bounded confidence, hashes, versions, assertion vocabulary, timestamp format, and collection limits.
- [x] Restore a deterministic in-process RS256 OIDC test issuer with discovery/JWKS documents, authorization-code state, PKCE, nonce, refresh rotation, and logout revocation.
- [x] Consume mock authorization codes before validating PKCE so a failed exchange cannot be retried with a guessed verifier.
- [ ] Execute the focused schema and OIDC tests, then the complete backend pytest suite; the fixes are committed but not yet CI-verified.
- [ ] Confirm backend lint and frontend/Go jobs at the new branch head; run 53259305571 had Ruff, frontend, and Go jobs passing while backend pytest collection failed.


### Cognitive context snapshot minimum cardinality (2027-01-02)

- [x] Require at least one entity in a published cognitive context snapshot, matching `ContextAssemblyService.assemble`, which rejects an empty selected entity set.
- [x] Preserve empty relationship and evidence collections because both are valid for an entity-only context packet.
- [x] Add schema regression tests for the required entity and optional relationship/evidence collections.
- [ ] Confirm the focused schema test and complete backend suite pass in GitHub Actions.


### Context cardinality and OIDC refresh contract (2027-01-02)

- [x] Require at least one entity in a cognitive context snapshot, matching the context assembly service's non-empty selection invariant.
- [x] Preserve empty relationship and evidence arrays as valid when an entity-only context packet is assembled.
- [x] Add regression cases for the entity minimum and optional relationship/evidence collections.
- [x] Make the OIDC test provider issue a signed, tenant- and subject-bound access token after refresh instead of an opaque placeholder.
- [x] Preserve refresh-token rotation and make logout revoke the active refresh token.
- [x] Assert refreshed access-token issuer, audience, subject, and tenant claims in the integration test.
- [ ] Execute focused schema and OIDC tests and the complete backend suite against the current branch head.


### OIDC test-issuer protocol boundary hardening (2027-01-02)

- [x] Require S256 challenges to be exactly 43 unpadded base64url characters.
- [x] Bound state and nonce values and reject control characters in the deterministic test issuer.
- [x] Validate PKCE verifier syntax/length and tenant identifier bounds before token issuance.
- [x] Expire mock authorization codes after 60 seconds and consume them on every exchange attempt, including expiry, redirect, and PKCE failures.
- [x] Add regression cases for malformed challenges, state, nonce, verifier, tenant, expired codes, and replay after rejected exchanges.
- [ ] Execute the focused OIDC integration module and full backend suite in CI; source commits alone do not establish passing tests.


### Enterprise context schema dependency closure (2027-01-02)

- [x] Restore the entity schema loaded during EnterpriseContextService initialization.
- [x] Restore relationship, evidence, and append-only event schemas required by the same service.
- [x] Keep schema vocabularies aligned with runtime assertion classes, evidence review states, relationship version pins, and event envelope fields.
- [x] Add schema-load and payload-conformance regression tests, including unknown-field, confidence-bound, and evidence-status rejection cases.
- [ ] Run enterprise-context schema tests and the full backend suite in GitHub Actions; the prior run failed collection because the entity schema was absent.

- [x] Require relationship evidence to carry both relationship_id and relationship_version, and reject incomplete version pins in schema tests.


### Enterprise context actor identity canonicalization (2027-01-02)

- [x] Reject C0, DEL, and C1 control characters in server-recorded context actor IDs.
- [x] Reject leading/trailing whitespace so audit actor identities have one canonical representation.
- [x] Preserve printable Unicode subject identifiers and internal spaces for legitimate identity-provider subjects.
- [x] Add regression coverage for all 66 ASCII C0/DEL/C1 control code points, whitespace variants, empty/non-string/oversized identities, Unicode acceptance, and the exact 256-character boundary.
- [ ] Execute the focused enterprise-context pytest module and full backend suite; these source changes are committed but not yet test-verified.


### Actor identity Ruff follow-up (2027-01-02)

- [x] Inspect push CI run 53289430333: frontend contract tests, typecheck/build, and Go formatting/unit/race/vet passed; backend Ruff stopped before pytest.
- [x] Apply Ruff's exact PIE808 correction to the C0 control-codepoint parametrization by using `range(0x20)`; retain the explicit DEL and C1 ranges.
- [ ] Confirm a fresh CI run reports backend Ruff clean and proceeds to pytest; the prior backend pytest step was skipped after lint failure.


### Workflow runtime identity and idempotency validation (2027-01-02)

- [x] Validate tenant, company and subject identifiers before run persistence; reject empty, oversized, edge-whitespace and C0/DEL/C1 control-character identities while preserving printable Unicode and existing company namespace values.
- [x] Restrict idempotency keys to 1–128 ASCII header-safe characters from the documented alphanumeric/dot/underscore/colon/hyphen vocabulary.
- [x] Add parameterized regression coverage for 30 invalid scope identity combinations and 11 unsafe idempotency-key forms, plus the exact 128-character accepted boundary.
- [ ] Execute the focused workflow runtime idempotency tests and Ruff; no test result is claimed from source changes alone.
- [ ] Confirm backend pytest proceeds and passes on the latest PR head.


### Trusted workflow handler registration (2027-01-02)

- [x] Restrict runtime handler keys to the immutable capability reference form `capability:<id>@<semver>`; reject unversioned aliases, module-like paths, malformed identifiers, and non-callable handlers before registry mutation.
- [x] Preserve supported semantic-version prerelease and build metadata in trusted handler keys.
- [x] Add regression cases for malformed keys, path/control-character injection, invalid semantic versions, valid pinned versions, non-callable handlers, and duplicate registration.
- [ ] Run the focused workflow runtime pytest module and Ruff; committed test cases are not passing-test evidence.
- [x] Inspect `backend/app/main.py`: the composition root derives handler keys only from immutable workflow capability pins and registers a server-owned dispatch closure that rechecks tenant-scoped agent/capability admission on every invocation; workflow definitions cannot provide import paths. Runtime registration now independently enforces the pinned `capability:<id>@<semver>` key.

### Durable workflow pending-job reference contract (2027-01-02)

- [x] Require pending-job markers to contain exactly the internal marker, canonical UUID job ID, and a recognized durable-job state.
- [x] Reject arbitrary job identifiers, unknown state labels, and extra caller-controlled marker properties before a workflow is moved to waiting.
- [x] Add focused tests for all eight durable job states, malformed IDs, invalid state types, and marker shape.
- [ ] Run the focused pytest module, Ruff, and the full backend suite; source changes are not test-pass evidence.


### Pending-job state type guard (2027-01-02)

- [x] Guard durable pending-job state membership with an explicit string type check so unhashable JSON values (arrays and objects) are rejected as invalid markers instead of raising `TypeError` during workflow execution.
- [x] Expand regression inputs to cover booleans and nested objects in addition to arrays, null, numbers, and unknown strings.
- [ ] Execute `pytest tests/test_workflow_pending_job_contract.py` and Ruff; source changes are not passing-test evidence.

### Workflow capability job marker integration (2027-01-02)

- [x] Reconcile the workflow runtime's exact three-field pending-job marker with the real capability dispatch adapter; remove the unrelated job-creation flag from the runtime marker.
- [x] Centralize marker construction and validate the durable job UUID and lifecycle state before a workflow node can enter waiting.
- [x] Add regression coverage for every durable job lifecycle state and malformed service data.
- [ ] Run focused backend pytest and Ruff, then verify an API-level queued-job → waiting-run → terminal-job → resumed-run integration in CI.


### Trusted workflow action registration types (2027-01-02)

- [x] Distinguish invalid registration argument types from invalid capability-reference values: non-string names and non-callable handlers raise `TypeError`.
- [x] Preserve `ValueError` for malformed pinned capability references and duplicate registrations.
- [x] Add dedicated tests for accepted references, malformed versions, unsafe names, invalid argument types, non-callable handlers, and duplicate registration.
- [ ] Confirm backend Ruff and the focused registration tests pass in GitHub Actions; the previous backend run failed on Ruff TRY004 before pytest started.


### Backend CI recovery: registration types, lifespan, and OIDC schema (2027-01-02)

- [x] Change invalid trusted-action argument types to raise `TypeError`, satisfying Ruff TRY004; preserve `ValueError` for malformed references.
- [x] Add registration contract tests for accepted pins, malformed references, wrong argument types, non-callable handlers, and duplicate preservation.
- [x] Replace the removed FastAPI shutdown event-handler API with an ASGI lifespan context that closes API-owned stores.
- [x] Restore the missing OIDC configuration validator imported by the authentication regression suite, with a strict versioned schema and asymmetric-algorithm allowlist.
- [ ] Confirm the new backend CI run completes pytest after collection; the earlier run exposed both missing-module and application-lifespan collection errors.


### OIDC endpoint URL canonicalization (2027-01-03)

- [x] Reject issuer URLs containing query strings, fragments, or user information so the configured issuer has one unambiguous identity.
- [x] Reject JWKS URLs containing fragments or user information while retaining query parameters for provider routing.
- [x] Validate malformed and out-of-range port syntax without raising from the configuration validator.
- [x] Add dedicated tests for safe endpoints, unsafe URL components, query compatibility, unknown properties, duplicate algorithms, non-object input, and input immutability.
- [ ] Run `pytest tests/test_authentication_config.py tests/test_authentication.py` and Ruff against the current branch head; no local backend environment is available in this run.
- [ ] Confirm backend CI reaches pytest and passes on the updated migration branch.
