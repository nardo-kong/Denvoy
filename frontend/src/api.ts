import type {
  AdminGrant,
  AdminInvitation,
  AdminMember,
  AgentInfo,
  Contact,
  ContactRequestItem,
  Conversation,
  InvitePreview,
  Me,
  Member,
  PublicConfig,
  Message,
  SessionInfo,
  Tenant,
} from "./types";

export class ApiError extends Error {
  status: number;
  code: string;
  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

function csrf(): string {
  const match = document.cookie.match(/(?:^|; )dv_csrf=([^;]+)/);
  return match ? decodeURIComponent(match[1]) : "";
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = { ...(init.headers as Record<string, string>) };
  if (init.body) headers["Content-Type"] = "application/json";
  if (init.method && init.method !== "GET") headers["X-CSRF-Token"] = csrf();
  const res = await fetch(`/api/v1${path}`, { credentials: "include", ...init, headers });
  const text = await res.text();
  const body = text ? JSON.parse(text) : null;
  if (!res.ok) {
    if (res.status === 401) window.dispatchEvent(new Event("dv-unauthorized"));
    const err = body?.error ?? body?.detail;
    throw new ApiError(
      res.status,
      typeof err === "object" ? err.code ?? "error" : "error",
      typeof err === "object" ? err.message : String(err ?? res.statusText)
    );
  }
  return body as T;
}

export const api = {
  me: () => request<Me>("/me"),
  publicConfig: () => request<PublicConfig>("/auth/config"),
  register: (email: string, password: string, displayName: string) =>
    request<{ user: { display_name: string }; session_id: string }>("/auth/register", {
      method: "POST",
      body: JSON.stringify({
        email,
        password,
        display_name: displayName,
        device_label: navigator.userAgent.slice(0, 80),
      }),
    }),
  login: (email: string, password: string) =>
    request<{ user: { display_name: string }; session_id: string }>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password, device_label: navigator.userAgent.slice(0, 80) }),
    }),
  redeem: (token: string, password: string, displayName?: string) =>
    request("/auth/invitations/redeem", {
      method: "POST",
      body: JSON.stringify({ token, password, display_name: displayName || undefined }),
    }),
  logout: () => request("/auth/logout", { method: "POST" }),
  invitePreview: (token: string) =>
    request<InvitePreview>(`/auth/invitations/preview?token=${encodeURIComponent(token)}`),
  acceptInvite: (token: string) =>
    request<{ tenant: { id: string; slug: string; name: string }; already_member: boolean }>(
      "/auth/invitations/accept",
      { method: "POST", body: JSON.stringify({ token }) }
    ),
  reset: (token: string, password: string) =>
    request("/auth/reset", { method: "POST", body: JSON.stringify({ token, new_password: password }) }),
  sessions: () => request<{ items: SessionInfo[] }>("/me/sessions"),
  revokeSession: (id: string) => request(`/me/sessions/${id}`, { method: "DELETE" }),
  revokeAll: () => request("/me/sessions/revoke-all", { method: "POST" }),

  conversations: (tenantId: string, includeArchived = false, cursor: string | null = null) =>
    request<{ items: Conversation[]; next_cursor: string | null }>(
      `/tenants/${tenantId}/conversations?include_archived=${includeArchived}` +
        (cursor ? `&cursor=${encodeURIComponent(cursor)}` : "")
    ),
  conversation: (tenantId: string, id: string) =>
    request<{ conversation: Conversation & { members: Member[] } }>(
      `/tenants/${tenantId}/conversations/${id}`
    ),
  createDirect: (tenantId: string, peerId: string) =>
    request<{ conversation: Conversation; created: boolean }>(`/tenants/${tenantId}/conversations`, {
      method: "POST",
      body: JSON.stringify({ kind: "direct", peer_id: peerId }),
    }),
  invokeAction: (
    tenantId: string,
    conversationId: string,
    messageId: string,
    actionId: string,
    clientActionId: string
  ) =>
    request<{
      action: { invocation_id: string; status: string; result: Record<string, unknown>; updated_at?: string | null };
      created: boolean;
    }>(`/tenants/${tenantId}/conversations/${conversationId}/messages/${messageId}/actions/${actionId}`, {
      method: "POST",
      body: JSON.stringify({ client_action_id: clientActionId }),
    }),
  createGroup: (tenantId: string, title: string, memberIds: string[]) =>
    request<{ conversation: Conversation; created: boolean }>(`/tenants/${tenantId}/conversations`, {
      method: "POST",
      body: JSON.stringify({ kind: "group", title, member_ids: memberIds }),
    }),
  messages: (tenantId: string, id: string, beforeSeq?: number, afterSeq?: number) =>
    request<{ items: Message[]; has_more: boolean; next_cursor: string | null; high_water_seq: string }>(
      `/tenants/${tenantId}/conversations/${id}/messages?limit=50${beforeSeq ? `&before_seq=${beforeSeq}` : ""}${
        afterSeq ? `&after_seq=${afterSeq}` : ""
      }`
    ),
  send: (tenantId: string, id: string, payload: Record<string, unknown>) =>
    request<{ message: Message; created: boolean }>(
      `/tenants/${tenantId}/conversations/${id}/messages`,
      { method: "POST", body: JSON.stringify(payload) }
    ),
  readState: (tenantId: string, id: string, seq: number) =>
    request(`/tenants/${tenantId}/conversations/${id}/read-state`, {
      method: "PUT",
      body: JSON.stringify({ last_read_seq: seq }),
    }),
  preferences: (tenantId: string, id: string, prefs: { muted?: boolean; archived?: boolean }) =>
    request(`/tenants/${tenantId}/conversations/${id}/preferences`, {
      method: "PATCH",
      body: JSON.stringify(prefs),
    }),
  patchConversation: (tenantId: string, id: string, payload: { title?: string; owner_principal_id?: string }) =>
    request(`/tenants/${tenantId}/conversations/${id}`, { method: "PATCH", body: JSON.stringify(payload) }),
  addMembers: (tenantId: string, id: string, principalIds: string[]) =>
    request(`/tenants/${tenantId}/conversations/${id}/members`, {
      method: "POST",
      body: JSON.stringify({ principal_ids: principalIds }),
    }),
  removeMember: (tenantId: string, id: string, principalId: string) =>
    request(`/tenants/${tenantId}/conversations/${id}/members/${principalId}`, { method: "DELETE" }),

  contacts: (tenantId: string) => request<{ items: Contact[] }>(`/tenants/${tenantId}/contacts`),
  agents: (tenantId: string) => request<{ items: AgentInfo[] }>(`/tenants/${tenantId}/agents`),

  pushKey: (tenantId: string) =>
    request<{ public_key: string; enabled: boolean }>(`/tenants/${tenantId}/push/public-key`),
  pushSubscribe: (tenantId: string, sub: PushSubscription) =>
    request(`/tenants/${tenantId}/push/subscriptions`, {
      method: "POST",
      body: JSON.stringify({ ...sub.toJSON(), device_id: navigator.userAgent.slice(0, 60) }),
    }),
  pushUnsubscribe: (tenantId: string, endpoint: string) =>
    request(`/tenants/${tenantId}/push/subscriptions`, {
      method: "DELETE",
      body: JSON.stringify({ endpoint, keys: { p256dh: "x", auth: "x" } }),
    }),
  pushTest: (tenantId: string) => request(`/tenants/${tenantId}/push/test`, { method: "POST", body: "{}" }),

  createTenant: (payload: { slug: string; name: string; admin_email: string }) =>
    request<{ tenant: { id: string; slug: string; name: string }; invitation: { token: string } }>(
      "/platform/tenants",
      { method: "POST", body: JSON.stringify(payload) }
    ),
  adminMembers: (tenantId: string, query = "") =>
    request<{ items: AdminMember[] }>(
      `/tenants/${tenantId}/admin/members${query ? `?query=${encodeURIComponent(query)}` : ""}`
    ),
  adminInvitations: (tenantId: string) =>
    request<{ items: AdminInvitation[] }>(`/tenants/${tenantId}/admin/invitations`),
  revokeInvitation: (tenantId: string, id: string) =>
    request(`/tenants/${tenantId}/admin/invitations/${id}`, { method: "DELETE" }),
  patchMember: (tenantId: string, userId: string, status: "active" | "disabled") =>
    request(`/tenants/${tenantId}/admin/members/${userId}`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    }),
  createAdminGrant: (tenantId: string, principalA: string, principalB: string) =>
    request(`/tenants/${tenantId}/admin/contact-grants`, {
      method: "POST",
      body: JSON.stringify({ principal_a: principalA, principal_b: principalB }),
    }),
  adminGrants: (tenantId: string) =>
    request<{ items: AdminGrant[] }>(`/tenants/${tenantId}/admin/contact-grants`),
  revokeGrant: (tenantId: string, id: string) =>
    request(`/tenants/${tenantId}/admin/contact-grants/${id}`, { method: "DELETE" }),
  setContactPolicy: (tenantId: string, policy: string) =>
    request(`/tenants/${tenantId}/admin/tenant`, { method: "PATCH", body: JSON.stringify({ policy }) }),

  createContactInvite: (tenantId: string) =>
    request<{ token: string; expires_at: string }>(`/tenants/${tenantId}/contact-invites`, { method: "POST", body: "{}" }),
  redeemContactInvite: (tenantId: string, token: string) =>
    request<{ status: string }>(`/tenants/${tenantId}/contact-invites/redeem`, {
      method: "POST",
      body: JSON.stringify({ token }),
    }),
  contactRequests: (tenantId: string, direction: "incoming" | "outgoing") =>
    request<{ items: ContactRequestItem[] }>(
      `/tenants/${tenantId}/contact-requests?direction=${direction}`
    ),
  respondContactRequest: (tenantId: string, id: string, action: "accept" | "reject" | "cancel") =>
    request(`/tenants/${tenantId}/contact-requests/${id}/${action}`, { method: "POST", body: "{}" }),

  invite: (tenantId: string, email: string, role: string) =>
    request<{ id: string; token: string; expires_at: string }>(`/tenants/${tenantId}/admin/invitations`, {
      method: "POST",
      body: JSON.stringify({ email, role }),
    }),
  resetLink: (tenantId: string, email: string) =>
    request<{ token: string }>(`/tenants/${tenantId}/admin/password-resets`, {
      method: "POST",
      body: JSON.stringify({ email }),
    }),
  adminAgents: (tenantId: string) =>
    request<{ items: { id: string; slug: string; display_name: string; status: string }[] }>(
      `/tenants/${tenantId}/admin/agents`
    ),
  createAgent: (tenantId: string, payload: Record<string, unknown>) =>
    request<{ id: string; principal_id: string }>(`/tenants/${tenantId}/admin/agents`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  issueCredential: (tenantId: string, agentId: string) =>
    request<{ key_id: string; secret: string; webhook_secret: string }>(
      `/tenants/${tenantId}/admin/agents/${agentId}/credentials`,
      { method: "POST", body: "{}" }
    ),
  grantAgent: (tenantId: string, agentId: string, conversationId: string, mode: string) =>
    request(`/tenants/${tenantId}/admin/agents/${agentId}/grants/${conversationId}`, {
      method: "PUT",
      body: JSON.stringify({ delivery_mode: mode }),
    }),
};

export function deviceLabel(): string {
  const ua = navigator.userAgent;
  if (/iPhone/.test(ua)) return "iPhone";
  if (/iPad/.test(ua)) return "iPad";
  if (/Android/.test(ua)) return "Android";
  if (/Macintosh/.test(ua)) return "Mac";
  if (/Windows/.test(ua)) return "Windows";
  return "Browser";
}

export type { Me, Tenant };
