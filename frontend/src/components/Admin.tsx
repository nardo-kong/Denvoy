import { useEffect, useState } from "react";
import { ApiError, api } from "../api";
import type { Conversation } from "../types";

type AdminAgent = { id: string; slug: string; display_name: string; status: string };

export function Admin({
  tenantId,
  conversations,
  onBack,
}: {
  tenantId: string;
  conversations: Conversation[];
  onBack: () => void;
}) {
  const [email, setEmail] = useState("");
  const [role, setRole] = useState("member");
  const [inviteLink, setInviteLink] = useState<string | null>(null);
  const [resetLink, setResetLink] = useState<string | null>(null);
  const [agents, setAgents] = useState<AdminAgent[]>([]);
  const [slug, setSlug] = useState("");
  const [agentName, setAgentName] = useState("");
  const [callback, setCallback] = useState("");
  const [credential, setCredential] = useState<{ key_id: string; secret: string; webhook_secret: string } | null>(null);
  const [grantAgentId, setGrantAgentId] = useState("");
  const [grantConvId, setGrantConvId] = useState("");
  const [grantMode, setGrantMode] = useState("mention_only");
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function loadAgents() {
    try {
      setAgents((await api.adminAgents(tenantId)).items);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load agents");
    }
  }

  useEffect(() => {
    void loadAgents();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tenantId]);

  async function run<T>(fn: () => Promise<T>, ok: string): Promise<T | null> {
    setError(null);
    setMessage(null);
    try {
      const result = await fn();
      setMessage(ok);
      return result;
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Request failed");
      return null;
    }
  }

  return (
    <div className="list-pane wide">
      <div className="pane-head">
        <button className="icon-btn back" onClick={onBack} aria-label="Back">
          ‹
        </button>
        <h2>Admin</h2>
      </div>
      {error && <div className="form-error">{error}</div>}
      {message && <div className="form-ok">{message}</div>}

      <section className="section">
        <h3>Invite a member</h3>
        <div className="form-grid">
          <input placeholder="email@example.com" value={email} onChange={(e) => setEmail(e.target.value)} />
          <select value={role} onChange={(e) => setRole(e.target.value)}>
            <option value="member">Member</option>
            <option value="admin">Tenant admin</option>
          </select>
          <button
            className="primary"
            onClick={async () => {
              const res = await run(() => api.invite(tenantId, email, role), "Invitation created");
              if (res) setInviteLink(`${location.origin}/?invite=${encodeURIComponent(res.token)}`);
            }}
          >
            Create invitation
          </button>
        </div>
        {inviteLink && (
          <div className="secret-box">
            <p className="small">Share this one-time link privately with the intended person (valid 48 hours):</p>
            <code>{inviteLink}</code>
          </div>
        )}
        <p className="muted small">The link is shown once. Delivery is your responsibility in this prototype.</p>
        <div className="row wrap">
          <input placeholder="email for password reset" value={email} onChange={(e) => setEmail(e.target.value)} />
          <button
            className="secondary"
            onClick={async () => {
              const res = await run(() => api.resetLink(tenantId, email), "Reset link created");
              if (res) setResetLink(`${location.origin}/?reset=${encodeURIComponent(res.token)}`);
            }}
          >
            Create reset link
          </button>
        </div>
        {resetLink && (
          <div className="secret-box">
            <p className="small">One-time reset link (30 minutes):</p>
            <code>{resetLink}</code>
          </div>
        )}
      </section>

      <section className="section">
        <h3>Agents</h3>
        <div className="form-grid">
          <input placeholder="slug (e.g. elli)" value={slug} onChange={(e) => setSlug(e.target.value)} />
          <input placeholder="Display name" value={agentName} onChange={(e) => setAgentName(e.target.value)} />
          <input
            placeholder="Callback URL (https://… or http://echo:9000/webhook)"
            value={callback}
            onChange={(e) => setCallback(e.target.value)}
          />
          <button
            className="primary"
            onClick={async () => {
              const ok = await run(
                () =>
                  api.createAgent(tenantId, {
                    slug,
                    display_name: agentName,
                    callback_url: callback || null,
                    allowed_conversation_types: "dm,group",
                  }),
                "Agent registered"
              );
              if (ok) {
                setSlug("");
                setAgentName("");
                setCallback("");
                void loadAgents();
              }
            }}
          >
            Register agent
          </button>
        </div>
        <div className="agent-list">
          {agents.map((a) => (
            <div key={a.id} className="agent-row">
              <div>
                <strong>{a.display_name}</strong>
                <div className="muted small">
                  {a.slug} · {a.status}
                </div>
              </div>
              <button
                className="secondary small"
                onClick={async () => {
                  const cred = await run(() => api.issueCredential(tenantId, a.id), "Credential issued — copy it now");
                  if (cred) setCredential(cred);
                }}
              >
                Issue credential
              </button>
            </div>
          ))}
        </div>
        {credential && (
          <div className="secret-box">
            <p className="small">These values are shown once. Store them in the agent's secret manager.</p>
            <code>
              token: {credential.key_id}.{credential.secret}
            </code>
            <code>webhook secret: {credential.webhook_secret}</code>
          </div>
        )}
      </section>

      <section className="section">
        <h3>Grant an agent to a conversation</h3>
        <div className="form-grid">
          <select value={grantAgentId} onChange={(e) => setGrantAgentId(e.target.value)}>
            <option value="">Select agent</option>
            {agents.map((a) => (
              <option key={a.id} value={a.id}>
                {a.display_name}
              </option>
            ))}
          </select>
          <select value={grantConvId} onChange={(e) => setGrantConvId(e.target.value)}>
            <option value="">Select conversation</option>
            {conversations.map((c) => (
              <option key={c.id} value={c.id}>
                {c.title || "Direct message"}
              </option>
            ))}
          </select>
          <select value={grantMode} onChange={(e) => setGrantMode(e.target.value)}>
            <option value="mention_only">Mention only</option>
            <option value="observe_all">Observe all</option>
          </select>
          <button
            className="primary"
            disabled={!grantAgentId || !grantConvId}
            onClick={() => run(() => api.grantAgent(tenantId, grantAgentId, grantConvId, grantMode), "Grant saved")}
          >
            Save grant
          </button>
        </div>
      </section>
    </div>
  );
}
