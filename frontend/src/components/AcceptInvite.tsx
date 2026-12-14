import { useEffect, useState } from "react";
import { ApiError, api } from "../api";
import type { InvitePreview } from "../types";

export function AcceptInvite({
  token,
  onCancel,
}: {
  token: string;
  onCancel: () => void;
}) {
  const [preview, setPreview] = useState<InvitePreview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.invitePreview(token).then(setPreview).catch((err) => {
      setError(err instanceof ApiError ? err.message : "Invitation not found");
    });
  }, [token]);

  async function accept() {
    setBusy(true);
    setError(null);
    try {
      const res = await api.acceptInvite(token);
      localStorage.setItem("dv_tenant", res.tenant.id);
      localStorage.setItem("dv_auth_epoch", String(Date.now()));
      window.location.replace("/");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not accept the invitation");
      setBusy(false);
    }
  }

  return (
    <div className="login-screen">
      <div className="login-brand">
        <div className="brand-mark" aria-hidden>
          <span />
        </div>
        <h1>Join {preview?.tenant_name ?? "organisation"}</h1>
        <p>You are signed in. Accepting adds this organisation to your account without changing your password.</p>
      </div>
      <div className="login-card">
        {preview ? (
          <div className="invite-preview">
            <strong>{preview.tenant_name}</strong>
            <span className="muted small">
              Invited as {preview.role} · {preview.email_masked}
            </span>
            <span className="muted small">Expires {new Date(preview.expires_at).toLocaleString()}</span>
          </div>
        ) : (
          <p className="muted small">{error ?? "Checking invitation…"}</p>
        )}
        {error && <div className="form-error">{error}</div>}
        <button className="primary" disabled={!preview || busy} onClick={accept}>
          {busy ? "Joining…" : "Join organisation"}
        </button>
        <button className="link" onClick={onCancel}>
          Not now
        </button>
      </div>
    </div>
  );
}
