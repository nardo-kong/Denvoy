import { useState } from "react";
import { ApiError, api } from "../api";

export function PlatformSection() {
  const [slug, setSlug] = useState("");
  const [name, setName] = useState("");
  const [adminEmail, setAdminEmail] = useState("");
  const [invite, setInvite] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  async function create() {
    setError(null);
    setMessage(null);
    try {
      const res = await api.createTenant({ slug, name, admin_email: adminEmail });
      setInvite(`${location.origin}/?invite=${encodeURIComponent(res.invitation.token)}`);
      setMessage(`Tenant ${res.tenant.name} created`);
      setSlug("");
      setName("");
      setAdminEmail("");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not create the organisation");
    }
  }

  return (
    <section className="section">
      <h3>Platform · create organisation</h3>
      {error && <div className="form-error">{error}</div>}
      {message && <div className="form-ok">{message}</div>}
      <div className="form-grid">
        <input placeholder="slug (lowercase, e.g. harbour-hotel)" value={slug} onChange={(e) => setSlug(e.target.value)} />
        <input placeholder="Organisation name" value={name} onChange={(e) => setName(e.target.value)} />
        <input
          placeholder="First admin email"
          value={adminEmail}
          onChange={(e) => setAdminEmail(e.target.value)}
        />
        <button className="primary" disabled={!slug || !name || !adminEmail} onClick={create}>
          Create organisation
        </button>
      </div>
      {invite && (
        <div className="secret-box">
          <p className="small">Send this one-time admin invitation through a trusted channel:</p>
          <code>{invite}</code>
        </div>
      )}
    </section>
  );
}
