# AgentMan

AgentMan is a unified workspace for creating, testing, operating, and improving AI agents and intelligent business applications.

## Product identity

AgentMan is the only product name and user-facing brand. All imported source code, concepts, and capabilities are consolidated under this product identity.

## Product capabilities

- Conversational agent design
- Agent manifests, immutable versions, and registry
- Capability composition and reusable skills
- Bounded agent execution and tool access
- Workflow orchestration and multi-agent coordination
- Evaluation, execution evidence, memory, and governed improvement
- Dynamic interfaces and business application generation
- Identity, tenant isolation, permissions, audit, and observability

## Current milestone

The initial web workspace is built with Next.js, React, and TypeScript. It includes a Claude-inspired conversational layout, workspace navigation, starter prompts, and a local draft flow.

The current interface is a frontend prototype. It does not yet call a model or execute agents.

## Source consolidation

Existing uploaded source files are the implementation basis. They are being reviewed and consolidated into one AgentMan codebase. Reuse working code where it is safe and maintainable; preserve provenance in engineering notes, not in the user-facing product identity.

## Development

```bash
npm install
npm run dev
```

Open http://localhost:3000.

## Architecture principles

- One product identity: AgentMan.
- One authoritative agent registry, execution lifecycle, permission model, and audit trail.
- Contract-first integration between the web application and backend.
- Immutable agent versions and evidence-backed evaluation.
- Capability learning proposes new versions; it does not silently mutate published behavior.
- All model output and tool arguments are untrusted until validated.
- External, financial, destructive, and consequential actions require policy checks and appropriate approval.
- Agent execution must be bounded, isolated, observable, and recoverable.
- Keep provider secrets and privileged credentials server-side.
