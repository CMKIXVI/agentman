# AgentMan

AgentMan is the conversational workspace for creating, testing, operating, and improving AI agents.

## Product direction

- Claude-inspired, calm conversational workspace
- Agent creation from natural-language goals
- Agent library, workflows, capabilities, runs, and knowledge
- Designed to connect to the AgentBox platform API
- Cognitive Fabric concepts inform intent routing and dynamic workspaces
- YNDRA concepts inform reusable capabilities, memory, evaluation, and governed evolution

## Current milestone

This repository starts with the AgentMan web interface prototype. The first screen is intentionally frontend-first: it demonstrates the interaction model and a local agent-draft flow. It does **not** yet call an LLM or execute agents.

## Stack

- Next.js App Router
- React
- TypeScript
- Lucide icons

## Run locally

```bash
npm install
npm run dev
```

Open http://localhost:3000.

## Planned integration

The UI will connect to AgentBox as the source of truth for agent manifests, versions, permissions, executions, evaluations, and audit history. Keep model calls and privileged actions on the server; never expose provider secrets in the browser.
