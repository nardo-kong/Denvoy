import { useState } from "react";
import type { AgentInfo, Contact } from "../types";

export function Contacts({
  contacts,
  agents,
  onStartDM,
  onCreateGroup,
  onAdmin,
  isAdmin,
}: {
  contacts: Contact[];
  agents: AgentInfo[];
  onStartDM: (principalId: string) => void;
  onCreateGroup: (title: string, memberIds: string[]) => void;
  onAdmin: () => void;
  isAdmin: boolean;
}) {
  const [selected, setSelected] = useState<string[]>([]);
  const [title, setTitle] = useState("");
  const [creating, setCreating] = useState(false);

  function toggle(id: string) {
    setSelected((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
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
        {contacts.length === 0 && <p className="muted small">Your admin has not granted any contacts yet.</p>}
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
