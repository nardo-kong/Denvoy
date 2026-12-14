import type { Me, SessionInfo, Tenant } from "../types";
import { PlatformSection } from "./Platform";
import type { PushState } from "../pwa";

export function Profile({
  me,
  tenant,
  tenants,
  sessions,
  pushState,
  status,
  onSwitchTenant,
  onLogout,
  onRevokeSession,
  onRevokeAll,
  onEnablePush,
  onDisablePush,
  onTestPush,
}: {
  me: Me;
  tenant: Tenant;
  tenants: Tenant[];
  sessions: SessionInfo[];
  pushState: PushState;
  status: string;
  onSwitchTenant: (id: string) => void;
  onLogout: () => void;
  onRevokeSession: (id: string) => void;
  onRevokeAll: () => void;
  onEnablePush: () => void;
  onDisablePush: () => void;
  onTestPush: () => void;
}) {
  const pushLabel: Record<PushState, string> = {
    unsupported: "This browser does not support Web Push.",
    "needs-install": "On iPhone/iPad, add Denvoy to your Home Screen first, then enable notifications here.",
    blocked: "Notifications were dismissed. Enable them in your browser settings.",
    denied: "Notifications are blocked in your browser settings.",
    subscribed: "Notifications are enabled on this device.",
    available: "Notifications are available but not enabled yet.",
  };
  return (
    <div className="list-pane wide">
      <div className="pane-head">
        <h2>Profile</h2>
        <span className={`status-pill ${status}`}>{status}</span>
      </div>

      <section className="section">
        <div className="profile-row">
          <span className="avatar large">{me.display_name.slice(0, 1)}</span>
          <div>
            <strong>{me.display_name}</strong>
            <div className="muted small">{me.email}</div>
          </div>
        </div>
      </section>

      {!me.single_tenant && me.is_platform_operator && <PlatformSection />}

      {me.single_tenant ? (
        <section className="section">
          <h3>Workspace</h3>
          <p className="small">{tenant.name}</p>
        </section>
      ) : (
        <section className="section">
          <h3>Organisation</h3>
          <select value={tenant.id} onChange={(e) => onSwitchTenant(e.target.value)} aria-label="Switch tenant">
            {tenants.map((t) => (
              <option key={t.id} value={t.id}>
                {t.name} ({t.role})
              </option>
            ))}
          </select>
          <p className="muted small">
            Each organisation is isolated. Switching closes the current connection and reloads your data.
          </p>
        </section>
      )}

      <section className="section">
        <h3>Notifications</h3>
        <p className="small">{pushLabel[pushState]}</p>
        <div className="row wrap">
          {(pushState === "available" || pushState === "blocked") && (
            <button className="primary" onClick={onEnablePush}>
              Enable notifications
            </button>
          )}
          {pushState === "subscribed" && (
            <>
              <button className="secondary" onClick={onTestPush}>
                Send test notification
              </button>
              <button className="link" onClick={onDisablePush}>
                Disable on this device
              </button>
            </>
          )}
        </div>
        {pushState === "needs-install" && (
          <p className="muted small">
            Tap Share → “Add to Home Screen”, open Denvoy from the icon, then return here to enable notifications.
          </p>
        )}
      </section>

      <section className="section">
        <h3>Devices</h3>
        <div className="session-list">
          {sessions.map((s) => (
            <div key={s.id} className="session-row">
              <div>
                <strong>{s.device_label || "Browser"}</strong>
                <div className="muted small">
                  Last active {new Date(s.last_seen_at).toLocaleString()}
                  {s.current ? " · this device" : ""}
                </div>
              </div>
              {!s.current && (
                <button className="link" onClick={() => onRevokeSession(s.id)}>
                  Revoke
                </button>
              )}
            </div>
          ))}
        </div>
        <button className="link danger" onClick={onRevokeAll}>
          Sign out all devices
        </button>
      </section>

      <section className="section">
        <button className="secondary" onClick={onLogout}>
          Sign out
        </button>
      </section>
    </div>
  );
}
