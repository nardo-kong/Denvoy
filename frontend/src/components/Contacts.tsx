import { useEffect, useState } from "react";
import { ApiError, api } from "../api";
import type { AgentInfo, Contact, ContactRequestItem } from "../types";

export function Contacts({
  tenantId,
  initialCode,
  contacts,
  agents,
  policy,
  refreshKey,
  onStartDM,
  onCreateGroup,
  onAdmin,
  onChanged,
  isAdmin,
}: {
  tenantId: string;
  initialCode?: string | null;
  contacts: Contact[];
  agents: AgentInfo[];
  policy: "admin_only" | "mutual_invite";
  refreshKey: number;
  onStartDM: (principalId: string) => void;
  onCreateGroup: (title: string, memberIds: string[]) => void;
  onAdmin: () => void;
  onChanged: () => void;
  isAdmin: boolean;
}) {
  const [selected, setSelected] = useState<string[]>([]);
  const [title, setTitle] = useState("");
  const [creating, setCreating] = useState(false);
  const [incoming, setIncoming] = useState<ContactRequestItem[]>([]);
  const [outgoing, setOutgoing] = useState<ContactRequestItem[]>([]);
  const [inviteLink, setInviteLink] = useState<string | null>(null);
  const [copiedSignup, setCopiedSignup] = useState(false);
  const [redeemCode, setRedeemCode] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!initialCode) return;
    let cancelled = false;
    api
      .redeemContactInvite(tenantId, initialCode)
      .then(() => !cancelled && onChanged())
      .catch((err) => !cancelled && setError(err instanceof ApiError ? err.message : "Could not redeem the invitation"));
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialCode, tenantId]);

  useEffect(() => {
    let cancelled = false;
    Promise.all([
      api.contactRequests(tenantId, "incoming"),
      api.contactRequests(tenantId, "outgoing"),
    ])
      .then(([inc, out]) => {
        if (cancelled) return;
        setIncoming(inc.items);
        setOutgoing(out.items);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [tenantId, refreshKey]);

  function toggle(id: string) {
    setSelected((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  }

  async function createInvite() {
    setError(null);
    try {
      const res = await api.createContactInvite(tenantId);
      setInviteLink(`${location.origin}/?contact=${encodeURIComponent(res.token)}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not create an invitation");
    }
  }

  async function redeem() {
    setError(null);
    try {
      await api.redeemContactInvite(tenantId, redeemCode.trim());
      setRedeemCode("");
      onChanged();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not redeem the invitation");
    }
  }

  async function respond(id: string, action: "accept" | "reject" | "cancel") {
    setError(null);
    try {
      await api.respondContactRequest(tenantId, id, action);
      onChanged();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not update the request");
    }
  }

  return (
    <div className="list-pane wide">
      <div className="pane-head">
        <h2>Contacts &amp; Agents</h2>
        {isAdmin && (
          <button className="secondary small" onClick={onAdmin}>
            Admin
          </button>
        )}
      </div>

      {error && <div className="form-error">{error}</div>}

      {incoming.length > 0 && (
        <section className="section">
          <h3>Contact requests</h3>
          {incoming.map((req) => (
            <div key={req.id} className="contact-row">
              <span className="avatar" aria-hidden>
                {req.from.display_name.slice(0, 1)}
              </span>
              <div className="contact-main">
                <strong>{req.from.display_name}</strong>
                <span className="muted small">wants to add you</span>
              </div>
              <button className="secondary small" onClick={() => respond(req.id, "accept")}>
                Accept
              </button>
              <button className="link" onClick={() => respond(req.id, "reject")}>
                Reject
              </button>
            </div>
          ))}
        </section>
      )}

      {outgoing.length > 0 && (
        <section className="section">
          <h3>Waiting for approval</h3>
          {outgoing.map((req) => (
            <div key={req.id} className="contact-row">
              <div className="contact-main">
                <strong>{req.to.display_name}</strong>
                <span className="muted small">pending</span>
              </div>
              <button className="link" onClick={() => respond(req.id, "cancel")}>
                Cancel
              </button>
            </div>
          ))}
        </section>
      )}

      {policy === "mutual_invite" && (
        <section className="section">
          <h3>Add a contact</h3>
          <p className="muted small">
            The other person must create an account on this site first. Then create a one-time
            invitation, send it to them, and accept their request.
          </p>
          <button
            type="button"
            className="secondary small"
            onClick={() => {
              void navigator.clipboard?.writeText(location.origin).then(() => setCopiedSignup(true));
            }}
          >
            {copiedSignup ? "Sign-up link copied" : "Copy sign-up link"}
          </button>
          {inviteLink ? (
            <div className="secret-box">
              <p className="small">Share this one-time link with a colleague in this organisation:</p>
              <code>{inviteLink}</code>
              <button className="link" onClick={() => setInviteLink(null)}>
                Done
              </button>
            </div>
          ) : (
            <button className="secondary" onClick={createInvite}>
              Create a contact invitation
            </button>
          )}
          <div className="row wrap">
            <input
              placeholder="Or paste a contact invitation code"
              value={redeemCode}
              onChange={(e) => setRedeemCode(e.target.value)}
            />
            <button className="secondary" disabled={!redeemCode.trim()} onClick={redeem}>
              Redeem
            </button>
          </div>
        </section>
      )}

      <section className="section">
        <h3>Agents</h3>
        {agents.length === 0 && <p className="muted small">No agents are available to you yet.</p>}
        {agents.map((a) => (
          <div key={a.principal_id} className="contact-row">
            <span className="avatar agent" aria-hidden>
              {a.display_name.slice(0, 1)}
            </span>
            <div className="contact-main">
              <strong>
                {a.display_name} <span className="ai-tag">AI</span>
              </strong>
              <span className="muted small">{a.description || `Agent · ${a.allowed_conversation_types}`}</span>
            </div>
            {a.allowed_conversation_types.includes("dm") && (
              <button className="secondary small" onClick={() => onStartDM(a.principal_id)}>
                Message
              </button>
            )}
          </div>
        ))}
      </section>

      <section className="section">
        <h3>People</h3>
        {contacts.length === 0 && (
          <p className="muted small">
            {policy === "mutual_invite"
              ? "No contacts yet. Add someone with an invitation, or ask your admin."
              : "No contacts yet. Your organisation admin approves contact grants."}
          </p>
        )}
        {contacts.map((c) => (
          <div key={c.principal_id} className="contact-row">
            <label className="check">
              <input
                type="checkbox"
                checked={selected.includes(c.principal_id)}
                onChange={() => toggle(c.principal_id)}
                aria-label={`Select ${c.display_name}`}
              />
            </label>
            <span className="avatar" aria-hidden>
              {c.display_name.slice(0, 1)}
            </span>
            <div className="contact-main">
              <strong>{c.display_name}</strong>
              <span className="muted small">{c.kind === "agent" ? "Agent" : "Member"}</span>
            </div>
            <button className="secondary small" onClick={() => onStartDM(c.principal_id)}>
              Message
            </button>
          </div>
        ))}
      </section>

      {contacts.length > 0 && (
        <section className="section group-create">
          <h3>New group</h3>
          {!creating ? (
            <button className="secondary" onClick={() => setCreating(true)}>
              Create a group ({selected.length} selected)
            </button>
          ) : (
            <div className="group-form">
              <input
                placeholder="Group name"
                value={title}
                maxLength={80}
                onChange={(e) => setTitle(e.target.value)}
              />
              <div className="muted small">{selected.length} people selected</div>
              <div className="row">
                <button className="link" onClick={() => setCreating(false)}>
                  cancel
                </button>
                <button
                  className="primary"
                  disabled={!title.trim() || selected.length === 0}
                  onClick={() => {
                    onCreateGroup(title.trim(), selected);
                    setCreating(false);
                    setTitle("");
                    setSelected([]);
                  }}
                >
                  Create
                </button>
              </div>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
