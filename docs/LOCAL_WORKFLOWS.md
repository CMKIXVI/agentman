# Local workflow execution

AgentMan's local Go runtime includes a durable, tenant-scoped workflow-run service. A workflow is a bounded directed acyclic graph of up to 50 steps. Each step names an action registered by the runtime; the engine validates the graph and action availability before persisting a run. Steps execute in declaration order after their dependencies have succeeded. A failed step is persisted as failed and dependent steps are marked skipped.

## API

All endpoints require the trusted local adapter header `X-AgentMan-Tenant`. This header is not authentication and the service must remain bound to loopback until replaced with verified identity middleware.

Create and execute a workflow:

```http
POST /v1/workflow-runs
X-AgentMan-Tenant: local-workspace
Content-Type: application/json
```

```json
{
  "company_id": "COMPANY_ID",
  "workflow": {
    "name": "Prepare release notes",
    "steps": [
      {"id":"draft","name":"Draft","action":"text.prefix","input":{"prefix":"Release: ","text":"version 1.2"}},
      {"id":"format","name":"Format","action":"text.uppercase","input":{"text":"ready"},"depends_on":["draft"]}
    ]
  }
}
```

The response is the persisted run, including run and per-step states, timestamps, outputs and errors. Retrieve a run with `GET /v1/workflow-runs/{run_id}`; list a company's runs with `GET /v1/workflow-runs?company_id={company_id}`. Company authorization is checked against the tenant-scoped company store for every create, read and list operation. A foreign tenant sees a not-found response.

## Runtime action contract

Actions are registered in the Go process and implement `workflow.Action`: they receive a context and an input map and return an output map or an error. The runtime currently registers two deterministic local text actions, `text.uppercase` and `text.prefix`, as examples of the action boundary. They do not call an LLM, access the network, or mutate company data. Real tool/model actions must be added through explicit provider adapters and policy/approval checks rather than allowing arbitrary action names from requests.

## Durability and limitations

Run records are written atomically to `.agentman/workflow-runs.json` with restrictive file permissions. State is persisted before and after each action, so completed step outputs and terminal failures survive process restarts. A process crash while a step is marked running leaves an observable interrupted run; automatic replay is intentionally not enabled because actions may have non-idempotent side effects. Recovery/retry policies and idempotency keys are future work. The file store is single-process local persistence, not a multi-host queue. Run payloads should not contain secrets or private source documents.

Run `cd runtime/go && go test -race ./...` to verify the engine and API.
