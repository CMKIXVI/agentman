# AgentMan

AgentMan is an AI workforce platform. A company creates its workspace, selects the departments it needs, and AgentMan generates the agents, sub-agents, atomic agents, capabilities, data structures, dashboards, actions, workflows and integrations for those departments.

## Product experience

1. A user signs in and creates a company.
2. The user selects departments such as Sales, Project Management, HR, Finance or Operations.
3. AgentMan designs a company-specific workforce.
4. The company reviews and approves the generated structure.
5. AgentMan provisions the business data model, actions, workflows and dashboards.
6. Agents operate in the cloud or through a private Enterprise Node, according to company policy.

Customers use a conversational workspace and business dashboards. The underlying factory manages the complexity of agents and capabilities.

## Platform

- Web application: Next.js on Vercel.
- Cloud foundation: Supabase Auth, PostgreSQL, Row Level Security, Storage and Realtime.
- Core runtime: Go.
- Hybrid execution: Go Enterprise Node inside customer networks.
- Model intelligence: provider-independent orchestration, with local/offline adapters where configured.

## Repository status

The repository began as a frontend prototype. The consolidation branch now includes the measured source foundations, Go capability core, model-routing logic, Supabase company/workforce schema, email-link authentication, company creation and department selection UI.

The Supabase migrations establish organizations, memberships, department selection, agent hierarchy, immutable agent versions, capability bindings, actions, workflows, dashboard definitions, integration metadata, execution records and append-only audit events. The onboarding UI calls the company and department setup RPCs.

The live journey still requires a configured Supabase project, applied migrations and Vercel environment variables. Workforce generation, provisioning orchestration, dashboard data rendering, action execution, model/provider wiring and Enterprise Node registration remain to be implemented and verified.

## Development

```bash
npm install
npm run dev
```

## Engineering principles

- AgentMan is the only product identity.
- One tenant and permission authority.
- Shared company data models, with local data boundaries for hybrid deployments.
- Immutable, versioned agent and capability artifacts.
- Typed contracts for agents, capabilities, actions, workflows and events.
- Validate all model output and action arguments.
- Idempotent, durable execution with checkpoints and recovery.
- Approval and audit for consequential actions.
- Provider secrets remain server-side or node-side.
- Learning proposes candidates; it never silently mutates production behavior.

## Source consolidation

See:
- `docs/SOURCE_FOUNDATION_AUDIT.md`
- `docs/HYBRID_PLATFORM_ARCHITECTURE.md`
- `runtime/go/`
- `src/lib/intelligence/`
- `supabase/migrations/`
