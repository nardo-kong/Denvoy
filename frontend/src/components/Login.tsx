import { useEffect, useState } from "react";
import { ApiError, api } from "../api";
import type { InvitePreview } from "../types";

function extractToken(input: string): string {
  const value = input.trim();
  try {
    const url = new URL(value);
    const token = url.searchParams.get("invite") ?? url.searchParams.get("token");
    if (token) return token;
  } catch {
    /* not a URL */
  }
  const match = value.match(/[?&](?:invite|token)=([^&\s]+)/);
  return match ? decodeURIComponent(match[1]) : value;
}

export function Login({
  inviteToken,
  resetToken,
  onDone,
}: {
  inviteToken: string | null;
  resetToken: string | null;
  onDone: () => void;
}) {
  const [mode, setMode] = useState<"login" | "invite">(inviteToken ? "invite" : "login");
  const [token, setToken] = useState(inviteToken ? extractToken(inviteToken) : "");
  const [tokenInput, setTokenInput] = useState(inviteToken ?? "");
  const [preview, setPreview] = useState<InvitePreview | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!token || resetToken) return;
    let cancelled = false;
    setPreview(null);
    setPreviewError(null);
    api
      .invitePreview(token)
      .then((p) => !cancelled && setPreview(p))
      .catch((err) => !cancelled && setPreviewError(err instanceof ApiError ? err.message : "Invitation not found"));
    return () => {
      cancelled = true;
    };
  }, [token, resetToken]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (resetToken) await api.reset(resetToken, password);
      else if (mode === "invite") await api.redeem(token, password, name || undefined);
      else await api.login(email, password);
      onDone();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  function useToken() {
    const next = extractToken(tokenInput);
    if (!next) return;
    setToken(next);
    setError(null);
  }

  const showingInvite = mode === "invite" && !resetToken;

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
        <h2>{resetToken ? "Set a new password" : showingInvite ? "Accept your invitation" : "Sign in"}</h2>

        {resetToken ? (
          <p className="muted">Choose a new password. All existing sessions will be signed out.</p>
        ) : showingInvite ? (
          <>
            {preview ? (
              <div className="invite-preview">
                <strong>{preview.tenant_name}</strong>
                <span className="muted small">
                  Invitation for {preview.email_masked} · {preview.role}
                </span>
                <span className="muted small">Expires {new Date(preview.expires_at).toLocaleString()}</span>
              </div>
            ) : previewError ? (
              <div className="form-error" role="alert">
                {previewError}
              </div>
            ) : token ? (
              <p className="muted small">Checking invitation…</p>
            ) : (
              <div className="invite-token-form">
                <label>
                  Invitation link or code
                  <textarea
                    rows={2}
                    value={tokenInput}
                    onChange={(e) => setTokenInput(e.target.value)}
                    placeholder="Paste the link your admin sent you"
                  />
                </label>
                <button type="button" className="secondary" onClick={useToken} disabled={!tokenInput.trim()}>
                  Continue
                </button>
              </div>
            )}
            {preview && (
              <>
                <p className="muted small">
                  Choose a password to activate your account. The invitation is single-use.
                </p>
                <label>
                  Display name
                  <input value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" maxLength={120} />
                </label>
              </>
            )}
          </>
        ) : (
          <>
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
          </>
        )}

        {(!showingInvite || preview) && (
          <label>
            {showingInvite || resetToken ? "New password" : "Password"}
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete={showingInvite || resetToken ? "new-password" : "current-password"}
              minLength={showingInvite || resetToken ? 12 : 1}
              required
            />
          </label>
        )}

        {error && <div className="form-error" role="alert">{error}</div>}

        {(!showingInvite || preview) && (
          <button className="primary" disabled={busy} type="submit">
            {busy
              ? "Please wait…"
              : resetToken
                ? "Set new password"
                : showingInvite
                  ? "Set password & sign in"
                  : "Sign in"}
          </button>
        )}

        {!showingInvite && !resetToken && (
          <>
            <button type="button" className="link" onClick={() => setMode("invite")}>
              I have an invitation
            </button>
            <p className="muted small">Accounts are created by invitation from your organisation admin.</p>
          </>
        )}
        {showingInvite && !inviteToken && (
          <button type="button" className="link" onClick={() => setMode("login")}>
            Back to sign in
          </button>
        )}
      </form>
    </div>
  );
}
