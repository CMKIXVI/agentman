"use client";

import { useMemo, useRef, useState } from "react";
import { parseWorkflowValidationResult, workflowValidationErrorDetail } from "../lib/workflows/validation";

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
    setNodes(current => [...current, createNode(type, nextNodeId.current++)]);
    setNotice("Draft changed. Validate the updated definition before registration.");
  }

  function updateNode(nodeId: string, patch: Partial<WorkflowNode>) {
    setServerValidated(false);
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
    setNotice("Order changed. Validate the updated definition before registration.");
  }

  function removeNode(nodeId: string) {
    if (nodes.find(node => node.nodeId === nodeId)?.type === "trigger") {
      setNotice("The entry trigger is required and cannot be removed.");
      return;
    }
    setServerValidated(false);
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
      const controller = new AbortController();
      const timeout = window.setTimeout(() => controller.abort(), 12_000);
      let response: Response;
      try {
        response = await fetch("/api/workflows/validate", {
          method: "POST",
          headers: { "content-type": "application/json", accept: "application/json" },
          credentials: "same-origin",
          cache: "no-store",
          signal: controller.signal,
          body: JSON.stringify({ definition }),
        });
      } finally {
        window.clearTimeout(timeout);
      }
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
          <input value={workflowName} maxLength={160} onChange={event => { setServerValidated(false); setWorkflowName(event.target.value); }} />
        </label>
        <label style={{ display: "grid", gap: 5 }}>
          <span>Workflow ID</span>
          <input value={workflowId} maxLength={128} onChange={event => { setServerValidated(false); setWorkflowId(event.target.value); }} />
        </label>
        <label style={{ display: "grid", gap: 5 }}>
          <span>Immutable version</span>
          <input value={version} onChange={event => { setServerValidated(false); setVersion(event.target.value); }} />
        </label>
      </div>
      <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
        <button className="primary-action" type="button" disabled={nodes.length >= 100 || nodes.some(node => node.type === "trigger")} onClick={() => addNode("trigger")}>+ Add entry trigger</button>
        <button className="secondary-action" type="button" disabled={nodes.length >= 100} onClick={() => addNode("tool")}>+ Add capability step</button>
        <button className="secondary-action" type="button" onClick={validateWithServer} disabled={validationBusy}>
          {validationBusy ? "Validating…" : "Validate with server"}
        </button>
        <button className="secondary-action" type="button" onClick={copyDefinition}>Copy contract JSON</button>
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
      <div>
        <h3>Workflow definition preview</h3>
        <pre style={{ overflowX: "auto", padding: 14, borderRadius: 10, background: "var(--surface-muted, #f3f4f6)", fontSize: 12 }}>{JSON.stringify(definition, null, 2)}</pre>
      </div>
      <p><strong>Runtime boundary:</strong> the draft now uses the backend graph contract fields (workflow_id, version, entry_node_id, node_id, capability_ref and success edges). Server validation is connected through the same-origin Next.js API boundary; it does not persist, authorize registration, or execute workflows. Capability IDs and versions are resolved by the server during registration. Branching, joins, loops, parallelism and approvals remain unsupported.</p>
    </section>
  );
}
