import { useState } from "react";
import { ApiError, api } from "../api";

export function Login({ inviteToken, resetToken, onDone }: { inviteToken: string | null; resetToken: string | null; onDone: () => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (resetToken) await api.reset(resetToken, password);
      else if (inviteToken) await api.redeem(inviteToken, password, name || undefined);
      else await api.login(email, password);
      onDone();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="login-screen">
      <div className="login-brand">
        <div className="brand-mark" aria-hidden>
          <span />
        </div>
        <h1>Denvoy</h1>
        <p>Private conversations with the people — and agents — you trust.</p>
        <ul>
          <li>Invite-only, tenant-isolated messaging</li>
          <li>Agents join as named participants</li>
          <li>Works as an installable web app</li>
        </ul>
      </div>
      <form className="login-card" onSubmit={submit}>
        <h2>{resetToken ? "Set a new password" : inviteToken ? "Accept your invitation" : "Sign in"}</h2>
        {inviteToken && !resetToken ? (
          <>
            <p className="muted">
              Choose a password to activate your account. The invitation is valid for a single use and expires after 48
              hours.
            </p>
            <label>
              Display name
              <input value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" maxLength={120} />
            </label>
          </>
        ) : (
          <label>
            Email
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              autoComplete="username"
              required
            />
          </label>
        )}
        <label>
          {inviteToken || resetToken ? "New password" : "Password"}
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete={inviteToken || resetToken ? "new-password" : "current-password"}
            minLength={inviteToken || resetToken ? 12 : 1}
            required
          />
        </label>
        {error && <div className="form-error" role="alert">{error}</div>}
        <button className="primary" disabled={busy} type="submit">
          {busy ? "Please wait…" : resetToken ? "Set new password" : inviteToken ? "Set password & sign in" : "Sign in"}
        </button>
        {!inviteToken && !resetToken && <p className="muted small">Accounts are created by invitation from your organisation admin.</p>}
      </form>
    </div>
  );
}
