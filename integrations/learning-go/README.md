# AgentMan learning adapter contract (Go)

This module defines an AgentMan-owned, YNDRA-neutral interface for optional
learning adapters. It is not an upstream YNDRA client and does not claim API or
license compatibility with any project named YNDRA.

The host must construct `ExecutionContext` from authenticated server state.
Callers must validate context and inputs before dispatch. Adapter methods accept
Go `context.Context` so deadlines and cancellation can propagate, and writes
must be idempotent using the supplied key. Payloads are JSON-compatible and
capped at 64 KiB; identifiers are bounded and reject whitespace/control,
path-separator, and query characters.

Candidate proposals are not promotions. Evaluation, authorization, immutable
capability publication, and audit recording remain AgentMan responsibilities.
No upstream dependency is included until its exact repository, commit, module
path, and SPDX license have been verified.

Run `go test ./...`, `go test -race ./...`, and `go vet ./...` from this directory.
