"use client";

import { useMemo, useRef, useState } from "react";

type WorkflowNode = {
  id: string;
  type: "trigger" | "tool";
  name: string;
  capabilityId?: string;
  capabilityVersion?: string;
};

const createNode = (type: WorkflowNode["type"], index: number): WorkflowNode => ({
  id: `node-${index}-${type}`,
  type,
  name: type === "trigger" ? "Manual trigger" : "Capability step",
  ...(type === "tool" ? { capabilityId: "", capabilityVersion: "" } : {})
});

export default function WorkflowStudio() {
  const nextNodeId = useRef(2);
  const [nodes, setNodes] = useState<WorkflowNode[]>([createNode("trigger", 1)]);
  const [notice, setNotice] = useState("Draft only — nothing has been saved or executed.");
  const definition = useMemo(() => ({
    schema_version: "1.0",
    name: "Untitled workflow",
    nodes: nodes.map((node, index) => ({
      id: node.id,
      type: node.type,
      name: node.name,
      ...(node.type === "tool" ? {
        capability: {
          id: node.capabilityId,
          version: node.capabilityVersion
        }
      } : {}),
      ...(index > 0 ? { after: nodes[index - 1].id } : {})
    }))
  }), [nodes]);

  function addNode(type: WorkflowNode["type"]) {
    const node = createNode(type, nextNodeId.current++);
    setNodes(current => [...current, node]);
    setNotice("Draft changed. Save and execution are not connected.");
  }

  function updateNode(id: string, patch: Partial<WorkflowNode>) {
    setNodes(current => current.map(node => node.id === id ? { ...node, ...patch } : node));
    setNotice("Draft changed. Save and execution are not connected.");
  }

  function moveNode(index: number, direction: -1 | 1) {
    const target = index + direction;
    if (target < 0 || target >= nodes.length) return;
    setNodes(current => {
      const next = [...current];
      [next[index], next[target]] = [next[target], next[index]];
      return next;
    });
    setNotice("Order changed in this local draft.");
  }

  function removeNode(id: string) {
    setNodes(current => current.filter(node => node.id !== id));
    setNotice("Node removed from the local draft.");
  }

  async function copyDefinition() {
    const incomplete = nodes.find(node => node.type === "tool" && (!node.capabilityId?.trim() || !node.capabilityVersion?.trim()));
    if (incomplete) {
      setNotice('Complete the capability ID and immutable version for "' + incomplete.name + '" before copying the definition.');
      return;
    }
    if (!nodes.some(node => node.type === "trigger")) {
      setNotice("Add at least one trigger before copying the workflow definition.");
      return;
    }
    try {
      await navigator.clipboard.writeText(JSON.stringify(definition, null, 2));
      setNotice("Workflow definition copied as JSON. It has not been registered with the backend.");
    } catch {
      setNotice("Clipboard access was unavailable. Select and copy the JSON preview below.");
    }
  }

  return (
    <section aria-label="Workflow editor" style={{ display: "grid", gap: 18 }}>
      <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
        <button className="primary-action" type="button" onClick={() => addNode("trigger")}>+ Add trigger</button>
        <button className="secondary-action" type="button" onClick={() => addNode("tool")}>+ Add capability step</button>
        <button className="secondary-action" type="button" onClick={copyDefinition}>Copy workflow JSON</button>
      </div>
      <p role="status" aria-live="polite">{notice}</p>
      <div style={{ display: "grid", gap: 12 }}>
        {nodes.length === 0 && <p>No nodes yet. Add a trigger to begin a draft.</p>}
        {nodes.map((node, index) => (
          <article key={node.id} style={{ border: "1px solid var(--border, #d1d5db)", borderRadius: 12, padding: 14, display: "grid", gap: 10 }}>
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
              <strong>{index + 1}. {node.type === "trigger" ? "Trigger" : "Capability step"}</strong>
              <div style={{ display: "flex", gap: 6 }}>
                <button type="button" className="secondary-action" aria-label={`Move ${node.name} up`} disabled={index === 0} onClick={() => moveNode(index, -1)}>Move up</button>
                <button type="button" className="secondary-action" aria-label={`Move ${node.name} down`} disabled={index === nodes.length - 1} onClick={() => moveNode(index, 1)}>Move down</button>
                <button type="button" className="secondary-action" onClick={() => removeNode(node.id)}>Remove</button>
              </div>
            </div>
            <label style={{ display: "grid", gap: 5 }}>
              <span>Node name</span>
              <input value={node.name} onChange={event => updateNode(node.id, { name: event.target.value })} />
            </label>
            {node.type === "tool" && (
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: 10 }}>
                <label style={{ display: "grid", gap: 5 }}>
                  <span>Capability ID</span>
                  <input value={node.capabilityId ?? ""} required onChange={event => updateNode(node.id, { capabilityId: event.target.value })} placeholder="registered-capability-id" />
                </label>
                <label style={{ display: "grid", gap: 5 }}>
                  <span>Immutable version</span>
                  <input value={node.capabilityVersion ?? ""} required onChange={event => updateNode(node.id, { capabilityVersion: event.target.value })} placeholder="1.0.0" />
                </label>
              </div>
            )}
            {index < nodes.length - 1 && <p aria-hidden="true">↓ Next step</p>}
          </article>
        ))}
      </div>
      <div>
        <h3>Workflow definition preview</h3>
        <pre style={{ overflowX: "auto", padding: 14, borderRadius: 10, background: "var(--surface-muted, #f3f4f6)", fontSize: 12 }}>{JSON.stringify(definition, null, 2)}</pre>
      </div>
      <p><strong>Runtime boundary:</strong> this editor only drafts sequential trigger/tool nodes. It does not persist, authorize, or execute them. Capability IDs and versions must be verified against the server before registration. Branching, parallelism, loops and approvals are intentionally not offered.</p>
    </section>
  );
}
