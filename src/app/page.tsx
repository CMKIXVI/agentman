"use client";

import { FormEvent, useMemo, useState } from "react";
import {
  Activity, ArrowDown, ArrowUp, Bot, BrainCircuit, Check, ChevronDown,
  CircleHelp, Command, FileText, Folder, LayoutGrid, Library, MessageSquare,
  MoreHorizontal, Paperclip, Plus, Search, Settings2, Sparkles, Workflow,
  X
} from "lucide-react";

type Section = "Chat" | "Agents" | "Workflows" | "Capabilities" | "Runs" | "Knowledge";
type Message = { role: "user" | "assistant"; text: string };
type Agent = { id: string; name: string; description: string; status: "Draft" | "Active"; created: string };

const starters = [
  { icon: Bot, title: "Create an AI agent", prompt: "Build an agent that qualifies inbound sales leads, researches the company, scores intent, and drafts a personalized follow-up." },
  { icon: Workflow, title: "Build a workflow", prompt: "Create a workflow that checks new leads every morning, qualifies them, and prepares follow-up tasks for the sales team." },
  { icon: BrainCircuit, title: "Create a capability", prompt: "Create a reusable capability that researches a company from its website and returns a structured company brief." },
  { icon: LayoutGrid, title: "Build an application", prompt: "Build a lightweight CRM workspace for tracking leads, conversations, and next actions." }
];

const initialAgents: Agent[] = [
  { id: "sales-qualifier", name: "Sales lead qualifier", description: "Scores inbound leads and prepares the next best action.", status: "Active", created: "Starter example" },
  { id: "support-triage", name: "Support triage assistant", description: "Classifies support requests and routes them to the right queue.", status: "Draft", created: "Starter example" }
];

function titleFromPrompt(prompt: string) {
  const clean = prompt.replace(/^(build|create|make|design)\s+(an?\s+)?/i, "").trim();
  const words = clean.split(/\s+/).slice(0, 5);
  const title = words.join(" ").replace(/[.,!?]$/, "");
  return title ? title.charAt(0).toUpperCase() + title.slice(1) : "New agent";
}

export default function Home() {
  const [section, setSection] = useState<Section>("Chat");
  const [prompt, setPrompt] = useState("");
  const [messages, setMessages] = useState<Message[]>([]);
  const [agents, setAgents] = useState<Agent[]>(initialAgents);
  const [draft, setDraft] = useState<Agent | null>(null);
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [searchOpen, setSearchOpen] = useState(false);
  const [toast, setToast] = useState("");

  const nav: { label: Section; icon: typeof MessageSquare }[] = [
    { label: "Chat", icon: MessageSquare },
    { label: "Agents", icon: Bot },
    { label: "Workflows", icon: Workflow },
    { label: "Capabilities", icon: BrainCircuit },
    { label: "Runs", icon: Activity },
    { label: "Knowledge", icon: Library }
  ];

  const sectionTitle = useMemo(() => ({
    Chat: "What would you like to build?",
    Agents: "Your agents",
    Workflows: "Workflows",
    Capabilities: "Capabilities",
    Runs: "Execution history",
    Knowledge: "Knowledge library"
  }[section]), [section]);

  function newConversation() {
    setSection("Chat");
    setMessages([]);
    setDraft(null);
    setPrompt("");
  }

  function submitPrompt(event?: FormEvent) {
    event?.preventDefault();
    const value = prompt.trim();
    if (!value) return;
    const nextDraft: Agent = {
      id: `draft-${Date.now()}`,
      name: titleFromPrompt(value),
      description: value,
      status: "Draft",
      created: "Just now"
    };
    setMessages((current) => [
      ...current,
      { role: "user", text: value },
      { role: "assistant", text: "I've shaped your request into an initial agent brief. Review the draft below, then save it to your workspace. This prototype is not connected to a model or execution backend yet." }
    ]);
    setDraft(nextDraft);
    setPrompt("");
  }

  function saveDraft() {
    if (!draft) return;
    setAgents((current) => [draft, ...current]);
    setToast("Agent draft saved to your workspace");
    setSection("Agents");
    setMessages([]);
    setDraft(null);
    window.setTimeout(() => setToast(""), 2600);
  }

  return (
    <main className={`app-shell ${sidebarOpen ? "" : "sidebar-collapsed"}`}>
      {sidebarOpen && <aside className="sidebar">
        <div className="brand-row">
          <div className="brand-mark"><Sparkles size={17} /></div>
          <span className="brand-name">agentman</span>
          <button className="icon-button sidebar-toggle" aria-label="Collapse sidebar" onClick={() => setSidebarOpen(false)}><X size={16} /></button>
        </div>

        <button className="workspace-switch">
          <div className="workspace-avatar">A</div>
          <span><strong>AgentMan Studio</strong><small>Personal workspace</small></span>
          <ChevronDown size={15} />
        </button>

        <button className="new-chat-button" onClick={newConversation}><Plus size={16} /> New conversation <kbd>⌘ K</kbd></button>
        <button className="search-button" onClick={() => setSearchOpen((v) => !v)}><Search size={16} /> Search</button>
        {searchOpen && <input className="sidebar-search" autoFocus placeholder="Search your workspace..." />}

        <div className="nav-label">WORKSPACE</div>
        <nav className="nav-list">
          {nav.map(({ label, icon: Icon }) => (
            <button key={label} className={`nav-item ${section === label ? "active" : ""}`} onClick={() => setSection(label)}>
              <Icon size={17} strokeWidth={1.8} /><span>{label}</span>
              {label === "Agents" && <span className="nav-count">{agents.length}</span>}
            </button>
          ))}
        </nav>

        <div className="nav-label projects-label">PROJECTS <button aria-label="Add project"><Plus size={13} /></button></div>
        <button className="project-item"><span className="project-dot violet" /> Sales automation</button>
        <button className="project-item"><span className="project-dot amber" /> Business OS</button>
        <button className="project-item"><span className="project-dot green" /> Agent factory</button>

        <div className="sidebar-bottom">
          <div className="plan-card"><div className="plan-icon"><Command size={15} /></div><span><strong>AgentMan preview</strong><small>Connected services: not configured</small></span></div>
          <button className="profile-button"><div className="profile-avatar">U</div><span><strong>Your workspace</strong><small>Settings and members</small></span><MoreHorizontal size={17} /></button>
        </div>
      </aside>}

      <section className="main-panel">
        <header className="topbar">
          <div className="topbar-left">
            {!sidebarOpen && <button className="icon-button" onClick={() => setSidebarOpen(true)}><LayoutGrid size={17} /></button>}
            <span className="breadcrumb">Workspace</span><span className="crumb-slash">/</span><span className="breadcrumb-current">{section}</span>
          </div>
          <div className="topbar-actions">
            <span className="prototype-pill"><span /> Prototype</span>
            <button className="icon-button" aria-label="Help"><CircleHelp size={17} /></button>
            <button className="icon-button" aria-label="Settings"><Settings2 size={17} /></button>
          </div>
        </header>

        {section === "Chat" ? (
          <div className={`chat-stage ${messages.length ? "has-messages" : ""}`}>
            {messages.length === 0 ? (
              <div className="welcome-block">
                <div className="welcome-orb"><Sparkles size={22} /></div>
                <p className="eyebrow">YOUR AI WORKSPACE</p>
                <h1>{sectionTitle}</h1>
                <p className="welcome-copy">Create agents, connect capabilities, and turn business goals into work that gets done.</p>
                <form className="composer" onSubmit={submitPrompt}>
                  <textarea value={prompt} onChange={(e) => setPrompt(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submitPrompt(); } }} placeholder="Describe an agent, workflow, or business problem..." rows={3} />
                  <div className="composer-footer">
                    <div className="composer-tools"><button type="button" className="tool-button"><Paperclip size={16} /><span>Attach</span></button><span className="composer-hint">Be specific about the outcome you want</span></div>
                    <button className="send-button" type="submit" disabled={!prompt.trim()} aria-label="Send prompt"><ArrowUp size={17} /></button>
                  </div>
                </form>
                <div className="starter-heading">A GOOD PLACE TO START</div>
                <div className="starter-grid">
                  {starters.map(({ icon: Icon, title, prompt: starterPrompt }) => (
                    <button className="starter-card" key={title} onClick={() => setPrompt(starterPrompt)}>
                      <Icon size={18} /><strong>{title}</strong><span>{starterPrompt}</span><ArrowDown className="starter-arrow" size={14} />
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              <div className="conversation">
                <div className="conversation-messages">
                  {messages.map((message, index) => (
                    <div className={`message-row ${message.role}`} key={index}>
                      {message.role === "assistant" && <div className="assistant-avatar"><Sparkles size={15} /></div>}
                      <div className="message-content"><div className="message-author">{message.role === "user" ? "You" : "AgentMan"}</div><p>{message.text}</p></div>
                    </div>
                  ))}
                  {draft && <div className="draft-card">
                    <div className="draft-card-head"><div className="draft-icon"><Bot size={19} /></div><div><span className="draft-kicker">AGENT SPECIFICATION · DRAFT</span><h3>{draft.name}</h3></div><span className="draft-status">Draft</span></div>
                    <p>{draft.description}</p>
                    <div className="draft-meta"><span><Check size={13} /> Goal captured</span><span><Check size={13} /> Draft manifest concept</span><span><CircleHelp size={13} /> Tools not connected</span></div>
                    <div className="draft-actions"><button className="secondary-action" onClick={() => { setDraft(null); setMessages([]); }}>Discard</button><button className="primary-action" onClick={saveDraft}>Save agent draft <ArrowUp size={14} /></button></div>
                  </div>}
                </div>
                <form className="composer conversation-composer" onSubmit={submitPrompt}>
                  <textarea value={prompt} onChange={(e) => setPrompt(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submitPrompt(); } }} placeholder="Continue describing what you want to build..." rows={2} />
                  <div className="composer-footer"><div className="composer-tools"><button type="button" className="tool-button"><Paperclip size={16} /><span>Attach</span></button></div><button className="send-button" type="submit" disabled={!prompt.trim()}><ArrowUp size={17} /></button></div>
                </form>
              </div>
            )}
          </div>
        ) : (
          <div className="section-page">
            <div className="section-heading"><div><p className="eyebrow">AGENTMAN WORKSPACE</p><h1>{sectionTitle}</h1><p className="section-description">{section === "Agents" ? "Create, inspect, and manage the agents in your workspace." : section === "Workflows" ? "Design and run versioned workflows. The backend has an initial artifact and runtime API; the visual editor is not connected yet." : "A focused view of your AgentMan workspace. Backend data and actions are not connected in this prototype."}</p></div>
              {section === "Agents" && <button className="primary-action" onClick={newConversation}><Plus size={15} /> Create agent</button>}
            </div>
            {section === "Agents" ? <div className="agent-list">{agents.map((agent) => <article className="agent-row" key={agent.id}><div className="agent-row-icon"><Bot size={19} /></div><div className="agent-row-copy"><strong>{agent.name}</strong><p>{agent.description}</p><small>{agent.created} · {agent.id}</small></div><span className={`agent-status ${agent.status.toLowerCase()}`}>{agent.status}</span><button className="icon-button"><MoreHorizontal size={17} /></button></article>)}</div> :
              <div className="empty-panel"><div className="empty-icon">{section === "Runs" ? <Activity /> : section === "Capabilities" ? <BrainCircuit /> : section === "Workflows" ? <Workflow /> : <Folder />}</div><h3>{section} will live here</h3><p>{section === "Workflows" ? "Workflow artifacts and run APIs exist in the backend, but this screen is not yet a visual editor and does not save or execute workflows." : "This screen is a prototype placeholder. It does not yet load or mutate backend data."}</p></div>}
          </div>
        )}
        {toast && <div className="toast"><Check size={15} /> {toast}</div>}
        <footer className="main-footer"><span>AgentMan · Intelligent work, built together</span><span>Prototype mode · No external actions enabled</span></footer>
      </section>
    </main>
  );
}
