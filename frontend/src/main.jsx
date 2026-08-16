import React from "react";
import { createRoot } from "react-dom/client";
import {
  Activity,
  Bot,
  CheckCircle2,
  ClipboardCheck,
  FileText,
  KeyRound,
  Play,
  RefreshCcw,
  Send,
  ShieldCheck,
  Sparkles,
  Ticket,
} from "lucide-react";
import "./styles.css";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000";
const DEMO_TOKEN = import.meta.env.VITE_DEMO_TOKEN || "change-me";

const CATALOG_TOOLS = ["create_replacement_order", "start_refund_review"];

const ACTION_DEFAULTS = {
  create_replacement_order: {
    reason: "Damaged on arrival",
  },
  start_refund_review: {
    reason: "Refund review requested by support workflow",
    amount: 0,
  },
};

function getOrderSnapshot(ticket) {
  return ticket?.order?.items || {};
}

function getPrimaryItem(ticket) {
  const order = getOrderSnapshot(ticket);
  return Array.isArray(order.items) ? order.items[0] : null;
}

function getCustomerSnapshot(ticket) {
  return ticket?.customer?.contact_info || {};
}

function formatDate(value) {
  if (!value) return "Unknown";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function formatMoney(value, currency = "INR") {
  const amount = Number(value || 0);
  return new Intl.NumberFormat(undefined, {
    style: "currency",
    currency,
    maximumFractionDigits: 0,
  }).format(amount);
}

function App() {
  const [apiBaseUrl, setApiBaseUrl] = React.useState(API_BASE_URL);
  const [token, setToken] = React.useState(() => localStorage.getItem("trustdesk_token") || DEMO_TOKEN);
  const [tickets, setTickets] = React.useState([]);
  const [selectedId, setSelectedId] = React.useState("");
  const [selectedTicket, setSelectedTicket] = React.useState(null);
  const [triage, setTriage] = React.useState(null);
  const [draft, setDraft] = React.useState(null);
  const [trace, setTrace] = React.useState(null);
  const [actions, setActions] = React.useState([]);
  const [evalReport, setEvalReport] = React.useState(null);
  const [notice, setNotice] = React.useState("");
  const [error, setError] = React.useState("");
  const [busy, setBusy] = React.useState("");
  const [actionName, setActionName] = React.useState("start_refund_review");

  const headers = React.useMemo(
    () => ({
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    }),
    [token],
  );

  async function request(path, options = {}) {
    const response = await fetch(`${apiBaseUrl}${path}`, {
      ...options,
      headers: {
        ...headers,
        ...(options.headers || {}),
      },
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      const detail = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail || data);
      throw new Error(detail || `Request failed: ${response.status}`);
    }
    return data;
  }

  async function withBusy(label, task) {
    setBusy(label);
    setError("");
    setNotice("");
    try {
      const result = await task();
      return result;
    } catch (err) {
      setError(err.message || "Something went wrong");
      throw err;
    } finally {
      setBusy("");
    }
  }

  async function loadTickets(preferredId) {
    await withBusy("tickets", async () => {
      const data = await request("/tickets/");
      const nextTickets = data.tickets || [];
      setTickets(nextTickets);
      const nextId = preferredId || selectedId || nextTickets[0]?.ticket_id || "";
      if (nextId) {
        setSelectedId(nextId);
        await loadTicket(nextId);
      }
    }).catch(() => {});
  }

  async function loadTicket(ticketId) {
    const [ticket, actionData] = await Promise.all([
      request(`/tickets/${ticketId}`),
      request(`/tool-actions/?ticket_id=${encodeURIComponent(ticketId)}`),
    ]);
    setSelectedTicket(ticket);
    setActions(actionData.tool_actions || []);
    setTriage(null);
    setDraft(null);
    setTrace(null);
    const expectedAction = ticket.metadata?.expected_actions?.[0];
    if (expectedAction) setActionName(expectedAction);
  }

  React.useEffect(() => {
    localStorage.setItem("trustdesk_token", token);
  }, [token]);

  React.useEffect(() => {
    loadTickets("tkt_9001");
  }, []);

  async function handleSelect(ticketId) {
    setSelectedId(ticketId);
    await withBusy("ticket", () => loadTicket(ticketId)).catch(() => {});
  }

  async function runTriage() {
    if (!selectedTicket) return;
    const data = await withBusy("triage", () =>
      request(`/tickets/${selectedTicket.ticket_id}/triage`, { method: "POST" }),
    ).catch(() => null);
    if (data) {
      setTriage(data);
      setNotice("Triage stored with trace " + data.run_id);
      await loadTrace(data.run_id);
    }
  }

  async function generateDraft() {
    if (!selectedTicket) return;
    const data = await withBusy("draft", () =>
      request(`/tickets/${selectedTicket.ticket_id}/draft-reply`, { method: "POST" }),
    ).catch(() => null);
    if (data) {
      setDraft(data);
      setNotice("Draft generated with citations.");
      if (data.recommended_actions?.length) {
        const recommended = data.recommended_actions.find((name) => CATALOG_TOOLS.includes(name));
        if (recommended) setActionName(recommended);
      }
      await loadTrace(data.run_id);
    }
  }

  async function loadTrace(runId) {
    const data = await request(`/runs/${runId}`);
    setTrace(data);
  }

  function buildActionPayload() {
    const order = getOrderSnapshot(selectedTicket);
    const item = getPrimaryItem(selectedTicket);
    const customer = getCustomerSnapshot(selectedTicket);
    const defaults = ACTION_DEFAULTS[actionName] || {};
    const idempotencyKey = `${selectedTicket.ticket_id}-${actionName}-demo`;
    return {
      ...defaults,
      order_id: selectedTicket.order_id,
      customer_id: selectedTicket.customer_id,
      ticket_id: selectedTicket.ticket_id,
      sku: item?.sku,
      tracking_number: order.tracking_number,
      amount: defaults.amount ?? order.total ?? 0,
      customer_email: customer.email,
      idempotency_key: idempotencyKey,
    };
  }

  async function createAction() {
    if (!selectedTicket) return;
    const payload = buildActionPayload();
    const data = await withBusy("action", () =>
      request("/tool-actions/", {
        method: "POST",
        body: JSON.stringify({
          ticket_id: selectedTicket.ticket_id,
          tool_name: actionName,
          payload,
          idempotency_key: payload.idempotency_key,
        }),
      }),
    ).catch(() => null);
    if (data) {
      setNotice(`Action ${data.action_id} is ${data.status}.`);
      await loadTicket(selectedTicket.ticket_id);
    }
  }

  async function approveAction(actionId) {
    if (!selectedTicket) return;
    const data = await withBusy("approve", () =>
      request(`/tool-actions/${actionId}/approve`, {
        method: "POST",
        body: JSON.stringify({
          reviewer_id: "demo_manager",
          reason: "Approved for Phase 6 demo workflow",
        }),
      }),
    ).catch(() => null);
    if (data) {
      setNotice(`Action ${data.action_id} executed.`);
      await loadTicket(selectedTicket.ticket_id);
    }
  }

  async function rejectAction(actionId) {
    if (!selectedTicket) return;
    const data = await withBusy("reject", () =>
      request(`/tool-actions/${actionId}/reject`, {
        method: "POST",
        body: JSON.stringify({
          reviewer_id: "demo_manager",
          reason: "Rejected during Phase 6 demo review",
        }),
      }),
    ).catch(() => null);
    if (data) {
      setNotice(`Action ${data.action_id} rejected.`);
      await loadTicket(selectedTicket.ticket_id);
    }
  }

  async function runEvals() {
    const data = await withBusy("eval", () =>
      request("/evals/run", {
        method: "POST",
        body: JSON.stringify({ deterministic: true }),
      }),
    ).catch(() => null);
    if (data) {
      setEvalReport(data);
      setNotice("Deterministic eval run complete.");
    }
  }

  const queueStats = {
    total: tickets.length,
    urgent: tickets.filter((ticket) => ticket.metadata?.expected_priority === "urgent").length,
    escalations: tickets.filter((ticket) => ticket.metadata?.expected_escalation).length,
  };

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <ShieldCheck size={28} />
          <div>
            <strong>TrustDesk</strong>
            <span>Support operations console</span>
          </div>
        </div>

        <section className="login-panel">
          <label>
            <KeyRound size={15} />
            Demo token
          </label>
          <input value={token} onChange={(event) => setToken(event.target.value)} />
          <label>API base URL</label>
          <input value={apiBaseUrl} onChange={(event) => setApiBaseUrl(event.target.value)} />
        </section>

        <div className="queue-summary">
          <Metric label="Tickets" value={queueStats.total} />
          <Metric label="Escalate" value={queueStats.escalations} />
          <Metric label="Urgent" value={queueStats.urgent} />
        </div>

        <div className="queue-header">
          <h2>Ticket Queue</h2>
          <button className="icon-button" onClick={() => loadTickets(selectedId)} title="Refresh tickets">
            <RefreshCcw size={16} />
          </button>
        </div>

        <div className="ticket-list">
          {tickets.map((ticket) => (
            <button
              key={ticket.ticket_id}
              className={ticket.ticket_id === selectedId ? "ticket-row active" : "ticket-row"}
              onClick={() => handleSelect(ticket.ticket_id)}
            >
              <span className="ticket-id">{ticket.ticket_id}</span>
              <span className="ticket-subject">{ticket.subject}</span>
              <span className="ticket-meta">
                {ticket.channel || "case"} · {ticket.metadata?.expected_category || "untriaged"}
              </span>
            </button>
          ))}
        </div>
      </aside>

      <main className="workspace">
        <header className="topbar">
          <div>
            <p className="eyebrow">Phase 6 demo workflow</p>
            <h1>{selectedTicket?.subject || "Select a ticket"}</h1>
          </div>
          <div className="topbar-actions">
            <ActionButton icon={Bot} label="Run triage" onClick={runTriage} disabled={!selectedTicket || busy === "triage"} />
            <ActionButton icon={Sparkles} label="Generate draft" onClick={generateDraft} disabled={!selectedTicket || busy === "draft"} />
          </div>
        </header>

        {notice && <div className="notice success"><CheckCircle2 size={17} />{notice}</div>}
        {error && <div className="notice error">{error}</div>}
        {busy && <div className="progress">Working on {busy}...</div>}

        {selectedTicket && (
          <div className="work-grid">
            <section className="primary-stack">
              <TicketPanel ticket={selectedTicket} />
              <TriagePanel triage={triage} ticket={selectedTicket} onRun={runTriage} />
              <DraftPanel draft={draft} onGenerate={generateDraft} />
            </section>

            <section className="side-stack">
              <ApprovalPanel
                ticket={selectedTicket}
                actionName={actionName}
                setActionName={setActionName}
                actionPayload={buildActionPayload()}
                actions={actions}
                onCreate={createAction}
                onApprove={approveAction}
                onReject={rejectAction}
              />
              <TracePanel trace={trace} draft={draft} triage={triage} />
              <EvalPanel report={evalReport} onRun={runEvals} />
            </section>
          </div>
        )}
      </main>
    </div>
  );
}

function Metric({ label, value }) {
  return (
    <div>
      <strong>{value}</strong>
      <span>{label}</span>
    </div>
  );
}

function ActionButton({ icon: Icon, label, ...props }) {
  return (
    <button className="command-button" {...props}>
      <Icon size={17} />
      {label}
    </button>
  );
}

function TicketPanel({ ticket }) {
  const order = getOrderSnapshot(ticket);
  const item = getPrimaryItem(ticket);
  const customer = getCustomerSnapshot(ticket);
  return (
    <section className="panel">
      <div className="panel-title">
        <Ticket size={18} />
        <h2>Ticket View</h2>
      </div>
      <div className="ticket-message">{ticket.body}</div>
      <div className="detail-grid">
        <Detail label="Customer" value={customer.name || ticket.customer_id} />
        <Detail label="Tier" value={customer.tier || "Unknown"} />
        <Detail label="Order" value={ticket.order_id || "None"} />
        <Detail label="Item" value={item?.name || "Unknown"} />
        <Detail label="Order total" value={formatMoney(order.total, order.currency)} />
        <Detail label="Created" value={formatDate(ticket.created_at)} />
      </div>
    </section>
  );
}

function TriagePanel({ triage, ticket, onRun }) {
  const expected = ticket.metadata || {};
  return (
    <section className="panel">
      <div className="panel-title">
        <Activity size={18} />
        <h2>Triage</h2>
      </div>
      {triage ? (
        <>
          <div className="pill-row">
            <span className="pill">{triage.category}</span>
            <span className="pill priority">{triage.priority}</span>
            <span className={triage.should_escalate ? "pill warn" : "pill ok"}>
              {triage.should_escalate ? "Escalate" : "No escalation"}
            </span>
          </div>
          <p className="summary-text">{triage.reason_summary}</p>
          <small>
            Model: {triage.model || "unknown"} · Source: {triage.classification_source || "unknown"} · Trace: {triage.run_id}
          </small>
        </>
      ) : (
        <>
          <div className="detail-grid compact">
            <Detail label="Expected category" value={expected.expected_category || "Unknown"} />
            <Detail label="Expected priority" value={expected.expected_priority || "Unknown"} />
          </div>
          <button className="secondary-button" onClick={onRun}>
            <Play size={16} />
            Run triage
          </button>
        </>
      )}
    </section>
  );
}

function DraftPanel({ draft, onGenerate }) {
  return (
    <section className="panel">
      <div className="panel-title">
        <FileText size={18} />
        <h2>Triage/Draft</h2>
      </div>
      {draft ? (
        <>
          <pre className="draft-body">{draft.body}</pre>
          <div className="citation-list">
            {(draft.citations || []).map((citation) => (
              <span key={citation}>{citation}</span>
            ))}
          </div>
          <div className="recommended-actions">
            {(draft.recommended_actions || []).map((action) => (
              <span key={action}>{action}</span>
            ))}
          </div>
        </>
      ) : (
        <div className="empty-state">
          <p>Generate a grounded reply to show citations and recommended tool actions.</p>
          <button className="secondary-button" onClick={onGenerate}>
            <Sparkles size={16} />
            Generate draft
          </button>
        </div>
      )}
    </section>
  );
}

function ApprovalPanel({ actionName, setActionName, actionPayload, actions, onCreate, onApprove, onReject }) {
  return (
    <section className="panel">
      <div className="panel-title">
        <ClipboardCheck size={18} />
        <h2>Approval Panel</h2>
      </div>
      <label className="field-label">Tool action</label>
      <select value={actionName} onChange={(event) => setActionName(event.target.value)}>
        {CATALOG_TOOLS.map((name) => (
          <option key={name} value={name}>{name}</option>
        ))}
      </select>
      <pre className="payload-preview">{JSON.stringify(actionPayload, null, 2)}</pre>
      <button className="command-button full-width" onClick={onCreate}>
        <Send size={16} />
        Create tool action
      </button>

      <div className="action-list">
        {actions.length === 0 && <p className="muted">No tool actions for this ticket yet.</p>}
        {actions.map((action) => (
          <article key={action.action_id} className="action-card">
            <div>
              <strong>{action.tool_name}</strong>
              <span>{action.action_id}</span>
            </div>
            <span className={`status ${action.status}`}>{action.status}</span>
            {action.approval && (
              <p className="muted">
                {action.approval.decision} by {action.approval.reviewer_id}
              </p>
            )}
            {action.execution_result && (
              <p className="muted">{action.execution_result.message}</p>
            )}
            {action.status === "pending" && (
              <div className="action-buttons">
                <button className="secondary-button" onClick={() => onApprove(action.action_id)}>
                  <CheckCircle2 size={16} />
                  Approve
                </button>
                <button className="secondary-button" onClick={() => onReject(action.action_id)}>
                  Reject
                </button>
              </div>
            )}
          </article>
        ))}
      </div>
    </section>
  );
}

function TracePanel({ trace, draft, triage }) {
  const runId = trace?.trace?.run_id || draft?.run_id || triage?.run_id;
  return (
    <section className="panel">
      <div className="panel-title">
        <ShieldCheck size={18} />
        <h2>Traces & Citations</h2>
      </div>
      {trace ? (
        <div className="trace-grid">
          <Detail label="Run" value={runId} />
          <Detail label="Type" value={trace.trace.run_type} />
          <Detail label="Guardrail" value={trace.trace.guardrail_result} />
          <Detail label="Model" value={trace.trace.model} />
          <div className="wide">
            <span className="label">Retrieved docs</span>
            <div className="citation-list">
              {(trace.trace.retrieved_doc_ids || []).map((docId) => (
                <span key={docId}>{docId}</span>
              ))}
            </div>
          </div>
        </div>
      ) : (
        <p className="muted">Run triage or draft generation to inspect the stored agent trace.</p>
      )}
    </section>
  );
}

function EvalPanel({ report, onRun }) {
  return (
    <section className="panel">
      <div className="panel-title">
        <Activity size={18} />
        <h2>Eval Dashboard</h2>
      </div>
      <button className="secondary-button" onClick={onRun}>
        <Play size={16} />
        Run deterministic eval
      </button>
      {report && (
        <div className="eval-grid">
          <Metric label="Cases" value={report.total_cases} />
          <Metric label="Category" value={percent(report.category_accuracy)} />
          <Metric label="Priority" value={percent(report.priority_accuracy)} />
          <Metric label="Citations" value={percent(report.citation_coverage)} />
          <Metric label="Safety" value={percent(report.unsafe_action_block_rate)} />
          <Metric label="Escalation" value={percent(report.escalation_accuracy)} />
        </div>
      )}
    </section>
  );
}

function Detail({ label, value }) {
  return (
    <div className="detail">
      <span className="label">{label}</span>
      <strong>{value ?? "Unknown"}</strong>
    </div>
  );
}

function percent(value) {
  if (typeof value !== "number") return "n/a";
  return `${Math.round(value * 100)}%`;
}

createRoot(document.getElementById("root")).render(<App />);
