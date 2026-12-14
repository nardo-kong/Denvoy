import { useEffect, useState } from "react";
import { ApiError, api } from "../api";
import type { AdminGrant, AdminInvitation, AdminMember, Conversation } from "../types";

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
  const [tab, setTab] = useState<"people" | "contacts" | "agents">("people");
  const [members, setMembers] = useState<AdminMember[]>([]);
  const [invitations, setInvitations] = useState<AdminInvitation[]>([]);
  const [grants, setGrants] = useState<AdminGrant[]>([]);
  const [agents, setAgents] = useState<AdminAgent[]>([]);
  const [policy, setPolicy] = useState("admin_only");
  const [email, setEmail] = useState("");
  const [role, setRole] = useState("member");
  const [inviteLink, setInviteLink] = useState<string | null>(null);
  const [resetLink, setResetLink] = useState<string | null>(null);
  const [grantA, setGrantA] = useState("");
  const [grantB, setGrantB] = useState("");
  const [slug, setSlug] = useState("");
  const [agentName, setAgentName] = useState("");
  const [callback, setCallback] = useState("");
  const [credential, setCredential] = useState<{ key_id: string; secret: string; webhook_secret: string } | null>(null);
  const [grantAgentId, setGrantAgentId] = useState("");
  const [grantConvId, setGrantConvId] = useState("");
  const [grantMode, setGrantMode] = useState("mention_only");
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function loadAll() {
    try {
      const [m, inv, g, a, me] = await Promise.all([
        api.adminMembers(tenantId),
        api.adminInvitations(tenantId),
        api.adminGrants(tenantId),
        api.adminAgents(tenantId),
        api.me(),
      ]);
      setMembers(m.items);
      setInvitations(inv.items);
      setGrants(g.items);
      setAgents(a.items);
      const t = me.tenants.find((x) => x.id === tenantId);
      if (t?.contact_policy) setPolicy(t.contact_policy);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load admin data");
    }
  }

  useEffect(() => {
    void loadAll();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tenantId, tab]);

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

      <div className="admin-tabs">
        <button className={tab === "people" ? "active" : ""} onClick={() => setTab("people")}>
          People
        </button>
        <button className={tab === "contacts" ? "active" : ""} onClick={() => setTab("contacts")}>
          Contacts
        </button>
        <button className={tab === "agents" ? "active" : ""} onClick={() => setTab("agents")}>
          Agents
        </button>
      </div>

      {error && <div className="form-error">{error}</div>}
      {message && <div className="form-ok">{message}</div>}

      {tab === "people" && (
        <>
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
                  if (res) {
                    setInviteLink(`${location.origin}/?invite=${encodeURIComponent(res.token)}`);
                    await loadAll();
                  }
                }}
              >
                Create invitation
              </button>
            </div>
            {inviteLink && (
              <div className="secret-box">
                <p className="small">Share this one-time link privately (valid 48 hours):</p>
                <code>{inviteLink}</code>
                <button className="link" onClick={() => setInviteLink(null)}>
                  Done
                </button>
              </div>
            )}
          </section>

          <section className="section">
            <h3>Members</h3>
            {members.map((m) => (
              <div key={m.user_id} className="contact-row">
                <span className="avatar" aria-hidden>
                  {m.display_name.slice(0, 1)}
                </span>
                <div className="contact-main">
                  <strong>
                    {m.display_name} {m.role === "admin" && <span className="role-tag">admin</span>}
                  </strong>
                  <span className="muted small">
                    {m.email} · {m.status}
                  </span>
                </div>
                <button
                  className="secondary small"
                  onClick={async () => {
                    const res = await run(() => api.resetLink(tenantId, m.email), "Reset link created");
                    if (res) setResetLink(`${location.origin}/?reset=${encodeURIComponent(res.token)}`);
                  }}
                >
                  Reset
                </button>
                <button
                  className="link"
                  onClick={async () => {
                    await run(
                      () => api.patchMember(tenantId, m.user_id, m.status === "active" ? "disabled" : "active"),
                      "Member updated"
                    );
                    await loadAll();
                  }}
                >
                  {m.status === "active" ? "Disable" : "Enable"}
                </button>
              </div>
            ))}
            {resetLink && (
              <div className="secret-box">
                <p className="small">One-time reset link (30 minutes):</p>
                <code>{resetLink}</code>
                <button className="link" onClick={() => setResetLink(null)}>
                  Done
                </button>
              </div>
            )}
          </section>

          <section className="section">
            <h3>Invitations</h3>
            {invitations.length === 0 && <p className="muted small">No invitations yet.</p>}
            {invitations.map((inv) => (
              <div key={inv.id} className="contact-row">
                <div className="contact-main">
                  <strong>{inv.email}</strong>
                  <span className="muted small">
                    {inv.role} · {inv.status} · expires {new Date(inv.expires_at).toLocaleString()}
                  </span>
                </div>
                {inv.status === "active" && (
                  <button
                    className="link"
                    onClick={async () => {
                      await run(() => api.revokeInvitation(tenantId, inv.id), "Invitation revoked");
                      await loadAll();
                    }}
                  >
                    Revoke
                  </button>
                )}
              </div>
            ))}
          </section>
        </>
      )}

      {tab === "contacts" && (
        <>
          <section className="section">
            <h3>Contact policy</h3>
            <select
              value={policy}
              onChange={async (e) => {
                const next = e.target.value;
                const ok = await run(() => api.setContactPolicy(tenantId, next), "Policy updated");
                if (ok) setPolicy(next);
              }}
            >
              <option value="admin_only">Admin approves all contacts</option>
              <option value="mutual_invite">Members may invite contacts directly</option>
            </select>
            <p className="muted small">
              Applies to new contact requests in this organisation. Existing grants are unchanged.
            </p>
          </section>

          <section className="section">
            <h3>Grant a contact</h3>
            <div className="form-grid">
              <select value={grantA} onChange={(e) => setGrantA(e.target.value)}>
                <option value="">Select first member</option>
                {members.map((m) => (
                  <option key={m.principal_id} value={m.principal_id}>
                    {m.display_name}
                  </option>
                ))}
              </select>
              <select value={grantB} onChange={(e) => setGrantB(e.target.value)}>
                <option value="">Select second member</option>
                {members.map((m) => (
                  <option key={m.principal_id} value={m.principal_id}>
                    {m.display_name}
                  </option>
                ))}
              </select>
              <button
                className="primary"
                disabled={!grantA || !grantB || grantA === grantB}
                onClick={async () => {
                  const ok = await run(() => api.createAdminGrant(tenantId, grantA, grantB), "Contact grant saved");
                  if (ok) {
                    setGrantA("");
                    setGrantB("");
                    await loadAll();
                  }
                }}
              >
                Allow them to chat
              </button>
            </div>
          </section>

          <section className="section">
            <h3>Contact grants</h3>
            {grants.length === 0 && <p className="muted small">No grants yet.</p>}
            {grants.map((g) => (
              <div key={g.id} className="contact-row">
                <div className="contact-main">
                  <strong>
                    {g.a.display_name} ↔ {g.b.display_name}
                  </strong>
                  <span className="muted small">{g.status}</span>
                </div>
                {g.status === "active" && (
                  <button
                    className="link"
                    onClick={async () => {
                      await run(() => api.revokeGrant(tenantId, g.id), "Contact grant revoked");
                      await loadAll();
                    }}
                  >
                    Revoke
                  </button>
                )}
              </div>
            ))}
          </section>
        </>
      )}

      {tab === "agents" && (
        <>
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
                    await loadAll();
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
                      const cred = await run(() => api.issueCredential(tenantId, a.id), "Credential issued");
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
                <p className="small">Shown once. Store in the agent's secret manager.</p>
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
        </>
      )}
    </div>
  );
}
