"use client";

import { useMemo, useRef, useState } from "react";
import { parseWorkflowValidationResult, workflowValidationErrorDetail } from "../lib/workflows/validation";
import { isSafeCompanyId, isSafeWorkflowRunId, parseWorkflowRunEvents, parseWorkflowRunInput } from "../lib/workflows/run-input";

type NodeType = "trigger" | "tool";
type WorkflowNode = {
  nodeId: string;
  type: NodeType;
  name: string;
  capabilityId: string;
  capabilityVersion: string;
};

const createNode = (type: NodeType, index: number): WorkflowNode => ({
  nodeId: `node-${index}`,
  type,
  name: type === "trigger" ? "Manual trigger" : "Capability step",
  capabilityId: "",
  capabilityVersion: "",
});

const workflowIdPattern = /^[a-z0-9][a-z0-9._-]{2,127}$/;
const semverPattern = /^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$/;

export default function WorkflowStudio() {
  const nextNodeId = useRef(2);
  const [nodes, setNodes] = useState<WorkflowNode[]>([createNode("trigger", 1)]);
  const [workflowId, setWorkflowId] = useState("untitled-workflow");
  const [version, setVersion] = useState("0.1.0");
  const [workflowName, setWorkflowName] = useState("Untitled workflow");
  const [notice, setNotice] = useState("Local draft only — nothing has been saved or executed.");
  const [validationBusy, setValidationBusy] = useState(false);
  const [serverValidated, setServerValidated] = useState(false);
  const [registered, setRegistered] = useState(false);
  const [busyAction, setBusyAction] = useState<"register" | "run" | null>(null);
  const [companyId, setCompanyId] = useState("");
  const [runInput, setRunInput] = useState("{}");
  const [runId, setRunId] = useState("");
  const [runKey, setRunKey] = useState("");
  const [runEvents, setRunEvents] = useState<unknown[]>([]);

  const definition = useMemo(() => ({
    workflow_id: workflowId,
    version,
    name: workflowName,
    entry_node_id: nodes.find(node => node.type === "trigger")?.nodeId ?? "",
    nodes: nodes.map(node => ({
      node_id: node.nodeId,
      type: node.type,
      name: node.name,
      ...(node.type === "tool" ? {
        capability_ref: `${node.capabilityId.trim()}@${node.capabilityVersion.trim()}`,
        input: {},
      } : {}),
    })),
    edges: nodes.slice(1).map((node, index) => ({
      source_node_id: nodes[index].nodeId,
      target_node_id: node.nodeId,
      kind: "success" as const,
    })),
  }), [nodes, workflowId, version, workflowName]);

  function addNode(type: NodeType) {
    if (nodes.length >= 100) {
      setNotice("The v1 workflow contract supports at most 100 nodes.");
      return;
    }
    if (type === "trigger" && nodes.some(node => node.type === "trigger")) {
      setNotice("A workflow has exactly one entry trigger.");
      return;
    }
    setServerValidated(false);
    setRegistered(false);
    setRunKey(""); setRunId(""); setRunEvents([]);
    setNodes(current => [...current, createNode(type, nextNodeId.current++)]);
    setNotice("Draft changed. Validate the updated definition before registration.");
  }

  function updateNode(nodeId: string, patch: Partial<WorkflowNode>) {
    setServerValidated(false);
    setRegistered(false);
    setRunKey(""); setRunId(""); setRunEvents([]);
    setNodes(current => current.map(node => node.nodeId === nodeId ? { ...node, ...patch } : node));
    setNotice("Draft changed. Validate the updated definition before registration.");
  }

  function moveNode(index: number, direction: -1 | 1) {
    const target = index + direction;
    if (index <= 0 || target <= 0 || target >= nodes.length) return;
    setNodes(current => {
      const next = [...current];
      [next[index], next[target]] = [next[target], next[index]];
      return next;
    });
    setServerValidated(false);
    setRegistered(false);
    setRunKey(""); setRunId(""); setRunEvents([]);
    setNotice("Order changed. Validate the updated definition before registration.");
  }

  function removeNode(nodeId: string) {
    if (nodes.find(node => node.nodeId === nodeId)?.type === "trigger") {
      setNotice("The entry trigger is required and cannot be removed.");
      return;
    }
    setServerValidated(false);
    setRegistered(false);
    setRunKey(""); setRunId(""); setRunEvents([]);
    setNodes(current => current.filter(node => node.nodeId !== nodeId));
    setNotice("Node removed from the local draft.");
  }

  function validateDraft(): string | null {
    if (!workflowIdPattern.test(workflowId)) return "Workflow ID must be a lowercase identifier (3–128 characters).";
    if (!semverPattern.test(version)) return "Version must be a semantic version such as 1.0.0.";
    if (!workflowName.trim() || workflowName.length > 160) return "Workflow name is required (maximum 160 characters).";
    if (nodes.length === 0 || nodes.length > 100) return "Add between 1 and 100 workflow nodes.";
    if (nodes[0].type !== "trigger" || nodes.filter(node => node.type === "trigger").length !== 1) {
      return "The first node must be the workflow's only entry trigger.";
    }
    const incomplete = nodes.find(node => node.type === "tool" && (
      !/^[a-z0-9][a-z0-9._-]{2,127}$/.test(node.capabilityId.trim()) ||
      !semverPattern.test(node.capabilityVersion.trim())
    ));
    if (incomplete) return `Enter a valid capability ID and semantic version for "${incomplete.name}".`;
    if (nodes.some(node => !node.name.trim() || node.name.length > 160)) {
      return "Every node needs a name of at most 160 characters.";
    }
    return null;
  }

  async function validateWithServer() {
    const error = validateDraft();
    if (error) {
      setServerValidated(false);
      setNotice(error);
      return;
    }
    setValidationBusy(true);
    setServerValidated(false);
    try {
      const response = await fetch("/api/workflows/validate", {
        method: "POST",
        headers: { "content-type": "application/json", accept: "application/json" },
        credentials: "same-origin",
        cache: "no-store",
        signal: AbortSignal.timeout(12_000),
        body: JSON.stringify({ definition }),
      });
      let rawPayload: unknown;
      try {
        rawPayload = await response.json();
      } catch {
        setNotice("Workflow service returned an unreadable response. The draft was not validated.");
        return;
      }
      if (!response.ok) {
        setNotice(workflowValidationErrorDetail(rawPayload) || (response.status === 401
          ? "Sign in is required before server validation can run."
          : `Server validation failed (HTTP ${response.status}).`));
        return;
      }
      const payload = parseWorkflowValidationResult(rawPayload);
      if (!payload) {
        setNotice("Workflow service returned an invalid validation response. The draft was not validated.");
        return;
      }
      if (payload.valid) {
        setServerValidated(true);
        setNotice("Server validation passed. This draft is still not registered or executable.");
      } else {
        const first = payload.errors[0];
        setNotice(first ? `${first.path}: ${first.message}`
          : "The server rejected this workflow definition.");
      }
    } catch (error) {
      setNotice(error instanceof DOMException && error.name === "AbortError"
        ? "Workflow validation timed out. Your local draft is unchanged."
        : "Could not reach the workflow validation service. Your local draft is unchanged.");
    } finally {
      setValidationBusy(false);
    }
  }


  async function registerWorkflow() {
    if (!serverValidated) { setNotice("Validate the current draft with the server before registering it."); return; }
    setBusyAction("register");
    try {
      const response = await fetch("/api/workflows", {
        method: "POST", headers: { "content-type": "application/json", accept: "application/json" },
        credentials: "same-origin", cache: "no-store", signal: AbortSignal.timeout(15_000),
        body: JSON.stringify({ definition }),
      });
      const payload: unknown = await response.json().catch(() => null);
      if (!response.ok) { setNotice(workflowValidationErrorDetail(payload) || `Registration failed (HTTP ${response.status}).`); return; }
      setRegistered(true);
      setNotice("Immutable workflow version registered. Execution remains a separate action.");
    } catch { setNotice("Could not reach registration service. The draft remains available."); }
    finally { setBusyAction(null); }
  }

  async function startRun() {
    if (!registered) { setNotice("Register this immutable workflow version before starting a run."); return; }
    if (!isSafeCompanyId(companyId)) { setNotice("Enter a valid company ID before starting a tenant-scoped run."); return; }
    const parsed = parseWorkflowRunInput(runInput);
    if (!parsed.ok) { setNotice(parsed.error); return; }
    const input = parsed.value;
    const idempotencyKey = runKey || crypto.randomUUID();
    if (!runKey) setRunKey(idempotencyKey);
    setBusyAction("run"); setRunEvents([]);
    try {
      const response = await fetch(`/api/workflows/${encodeURIComponent(workflowId)}/versions/${encodeURIComponent(version)}/runs`, {
        method: "POST",
        headers: { "content-type": "application/json", accept: "application/json", "idempotency-key": idempotencyKey },
        credentials: "same-origin", cache: "no-store", signal: AbortSignal.timeout(30_000),
        body: JSON.stringify({ company_id: companyId, input }),
      });
      const payload: unknown = await response.json().catch(() => null);
      if (!response.ok) { setNotice(workflowValidationErrorDetail(payload) || `Run creation failed (HTTP ${response.status}).`); return; }
      if (!payload || typeof payload !== "object" || !("run_id" in payload) || typeof payload.run_id !== "string" || !isSafeWorkflowRunId(payload.run_id)) {
        setNotice("Runtime returned an unexpected run response; inspect run history before retrying."); return;
      }
      setRunId(payload.run_id);
      setRunKey("");
      setNotice(`Run ${payload.run_id} was accepted. Refresh events to inspect progress.`);
    } catch { setNotice("Run request timed out or the runtime could not be reached. Check run history before retrying."); }
    finally { setBusyAction(null); }
  }

  async function refreshRunEvents() {
    if (!runId || !isSafeCompanyId(companyId)) return;
    try {
      const response = await fetch(`/api/workflow-runs/${encodeURIComponent(runId)}/events?company_id=${encodeURIComponent(companyId)}&limit=200`, {
        credentials: "same-origin", cache: "no-store", signal: AbortSignal.timeout(12_000),
      });
      const payload: unknown = await response.json().catch(() => null);
      if (!response.ok) { setNotice(workflowValidationErrorDetail(payload) || `Could not load run events (HTTP ${response.status}).`); return; }
      const events = parseWorkflowRunEvents(payload);
      if (!events) { setNotice("Runtime returned an invalid or oversized event collection."); return; }
      setRunEvents(events); setNotice(`Loaded ${events.length} run event(s).`);
    } catch { setNotice("Could not refresh run events; the last event snapshot is unchanged."); }
  }

  async function copyDefinition() {
    const error = validateDraft();
    if (error) {
      setNotice(error);
      return;
    }
    try {
      await navigator.clipboard.writeText(JSON.stringify(definition, null, 2));
      setNotice("Contract-shaped workflow JSON copied. It is still a local draft, not a registered version.");
    } catch {
      setNotice("Clipboard access was unavailable. Select and copy the JSON preview below.");
    }
  }

  return (
    <section aria-label="Workflow editor" style={{ display: "grid", gap: 18 }}>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: 10 }}>
        <label style={{ display: "grid", gap: 5 }}>
          <span>Workflow name</span>
          <input value={workflowName} maxLength={160} onChange={event => { setServerValidated(false); setRegistered(false); setWorkflowName(event.target.value); }} />
        </label>
        <label style={{ display: "grid", gap: 5 }}>
          <span>Workflow ID</span>
          <input value={workflowId} maxLength={128} onChange={event => { setServerValidated(false); setRegistered(false); setWorkflowId(event.target.value); }} />
        </label>
        <label style={{ display: "grid", gap: 5 }}>
          <span>Immutable version</span>
          <input value={version} onChange={event => { setServerValidated(false); setRegistered(false); setVersion(event.target.value); }} />
        </label>
      </div>
      <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
        <button className="primary-action" type="button" disabled={nodes.length >= 100 || nodes.some(node => node.type === "trigger")} onClick={() => addNode("trigger")}>+ Add entry trigger</button>
        <button className="secondary-action" type="button" disabled={nodes.length >= 100} onClick={() => addNode("tool")}>+ Add capability step</button>
        <button className="secondary-action" type="button" onClick={validateWithServer} disabled={validationBusy}>
          {validationBusy ? "Validating…" : "Validate with server"}
        </button>
        <button className="secondary-action" type="button" onClick={copyDefinition}>Copy contract JSON</button>
        <button className="primary-action" type="button" onClick={registerWorkflow} disabled={!serverValidated || busyAction !== null || registered}>{busyAction === "register" ? "Registering…" : registered ? "Registered" : "Register immutable version"}</button>
      </div>
      <p role="status" aria-live="polite">{serverValidated ? "✓ " : ""}{notice}</p>
      <div style={{ display: "grid", gap: 12 }}>
        {nodes.length === 0 && <p>No nodes yet. Add an entry trigger to begin a draft.</p>}
        {nodes.map((node, index) => (
          <article key={node.nodeId} style={{ border: "1px solid var(--border, #d1d5db)", borderRadius: 12, padding: 14, display: "grid", gap: 10 }}>
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
              <strong>{index + 1}. {node.type === "trigger" ? "Entry trigger" : "Capability step"}</strong>
              <div style={{ display: "flex", gap: 6 }}>
                <button type="button" className="secondary-action" aria-label={`Move ${node.name} up`} disabled={index <= 1} onClick={() => moveNode(index, -1)}>Move up</button>
                <button type="button" className="secondary-action" aria-label={`Move ${node.name} down`} disabled={index === 0 || index === nodes.length - 1} onClick={() => moveNode(index, 1)}>Move down</button>
                <button type="button" className="secondary-action" disabled={node.type === "trigger"} onClick={() => removeNode(node.nodeId)}>Remove</button>
              </div>
            </div>
            <label style={{ display: "grid", gap: 5 }}>
              <span>Node name</span>
              <input value={node.name} maxLength={160} onChange={event => updateNode(node.nodeId, { name: event.target.value })} />
            </label>
            {node.type === "tool" && (
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: 10 }}>
                <label style={{ display: "grid", gap: 5 }}>
                  <span>Capability ID</span>
                  <input value={node.capabilityId} required maxLength={128} onChange={event => updateNode(node.nodeId, { capabilityId: event.target.value })} placeholder="registered-capability-id" />
                </label>
                <label style={{ display: "grid", gap: 5 }}>
                  <span>Immutable capability version</span>
                  <input value={node.capabilityVersion} required maxLength={128} onChange={event => updateNode(node.nodeId, { capabilityVersion: event.target.value })} placeholder="1.0.0" />
                </label>
              </div>
            )}
            {index < nodes.length - 1 && <p aria-hidden="true">↓ Success edge to next step</p>}
          </article>
        ))}
      </div>
      <section aria-label="Workflow execution" style={{ border: "1px solid var(--border, #d1d5db)", borderRadius: 12, padding: 14, display: "grid", gap: 10 }}>
        <h3>Run registered workflow</h3>
        <p>Registration and execution are separate authenticated operations. Runs are scoped to the company supplied here.</p>
        <label style={{ display: "grid", gap: 5 }}><span>Company ID</span><input value={companyId} maxLength={128} onChange={event => { setCompanyId(event.target.value); setRunKey(""); setRunId(""); setRunEvents([]); }} placeholder="company identifier" /></label>
        <label style={{ display: "grid", gap: 5 }}><span>Run input (JSON object)</span><textarea value={runInput} rows={4} onChange={event => { setRunInput(event.target.value); setRunKey(""); setRunId(""); setRunEvents([]); }} /></label>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <button type="button" className="primary-action" disabled={!registered || busyAction !== null} onClick={startRun}>{busyAction === "run" ? "Starting…" : "Start run"}</button>
          <button type="button" className="secondary-action" disabled={!runId} onClick={refreshRunEvents}>Refresh run events</button>
        </div>
        {runId && <p role="status">Run ID: <code>{runId}</code></p>}
        {runEvents.length > 0 && <ol aria-label="Workflow run events">{runEvents.map((event, index) => <li key={index}><pre style={{ overflowX: "auto" }}>{JSON.stringify(event, null, 2)}</pre></li>)}</ol>}
      </section>
      <div>
        <h3>Workflow definition preview</h3>
        <pre style={{ overflowX: "auto", padding: 14, borderRadius: 10, background: "var(--surface-muted, #f3f4f6)", fontSize: 12 }}>{JSON.stringify(definition, null, 2)}</pre>
      </div>
      <p><strong>Runtime boundary:</strong> the draft now uses the backend graph contract fields (workflow_id, version, entry_node_id, node_id, capability_ref and success edges). Server validation is connected through the same-origin Next.js API boundary; it does not persist, authorize registration, or execute workflows. Capability IDs and versions are resolved by the server during registration. Branching, joins, loops, parallelism and approvals remain unsupported.</p>
    </section>
  );
}
