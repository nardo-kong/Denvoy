export type Tenant = {
  id: string;
  slug: string;
  name: string;
  role: "admin" | "member";
  principal_id: string;
  contact_policy?: "admin_only" | "mutual_invite";
};

export type InvitePreview = {
  tenant_name: string;
  tenant_slug: string;
  email_masked: string;
  role: string;
  expires_at: string;
};

export type AdminMember = {
  user_id: string;
  principal_id: string;
  email: string;
  display_name: string;
  role: string;
  status: string;
};

export type AdminInvitation = {
  id: string;
  email: string;
  role: string;
  status: "active" | "used" | "expired" | "revoked";
  expires_at: string;
  created_at: string;
};

export type AdminGrant = {
  id: string;
  status: string;
  a: { principal_id: string; display_name: string };
  b: { principal_id: string; display_name: string };
};

export type ContactRequestItem = {
  id: string;
  status: string;
  from: { principal_id: string; display_name: string };
  to: { principal_id: string; display_name: string };
  created_at: string;
};

export type Me = {
  id: string;
  email: string;
  display_name: string;
  is_platform_operator: boolean;
  single_tenant?: boolean;
  tenants: Tenant[];
};

export type PublicConfig = {
  single_tenant: boolean;
  allow_public_signup: boolean;
  instance_name: string;
};

export type Member = {
  principal_id: string;
  kind: "human" | "agent";
  display_name: string;
  role: string;
  joined_seq: number;
  last_read_seq?: number;
};

export type Sender = {
  principal_id: string;
  kind: "human" | "agent";
  display_name: string;
};

export type CardTextBlock = { type: "text" | "markdown"; text: string };
export type FactsBlock = { type: "facts"; items: { label: string; value: string }[] };
export type SourceBlock = { type: "source"; title: string; url: string; snippet?: string | null };
export type DividerBlock = { type: "divider" };
export type StatusBlock = {
  type: "status";
  status: "pending" | "submitted" | "completed" | "failed" | "expired";
  label?: string | null;
};
export type CardAction = {
  id: string;
  label: string;
  style: "primary" | "secondary" | "danger";
  value?: Record<string, unknown>;
  expires_at?: string | null;
};
export type ActionsBlock = { type: "actions"; actions: CardAction[] };
export type CardBlock = CardTextBlock | FactsBlock | SourceBlock | DividerBlock | StatusBlock | ActionsBlock;

export type TextContent = { type: "text"; version: number; text: string };
export type CardContent = {
  type: "card";
  version: number;
  title?: string | null;
  fallback_text: string;
  blocks: CardBlock[];
};
export type MessageContent = TextContent | CardContent;

export type ActionState = {
  invocation_id: string;
  status: "pending" | "submitted" | "completed" | "failed" | "expired";
  result?: Record<string, unknown>;
  updated_at?: string | null;
};

export type Message = {
  id: string;
  conversation_id: string;
  seq: string;
  sender: Sender;
  client_message_id: string;
  content: MessageContent;
  preview?: string;
  action_states?: Record<string, ActionState>;
  mentions: { principal_id: string }[];
  reply_to_message_id: string | null;
  reply_to?: { id: string; seq: string; sender_principal_id: string; text: string | null; unavailable?: boolean } | null;
  created_at: string;
  localStatus?: "sending" | "failed";
};

export type Conversation = {
  id: string;
  kind: "direct" | "group";
  title: string | null;
  owner_principal_id: string;
  last_read_seq: number;
  unread_count: number;
  muted: boolean;
  archived: boolean;
  last_activity_at: string;
  last_message: Message | null;
  high_water_seq: string;
  joined_seq?: number;
  members?: Member[];
};

export type Contact = {
  principal_id: string;
  kind: "human" | "agent";
  display_name: string;
  description?: string | null;
};

export type AgentInfo = Contact & {
  agent_id: string;
  allowed_conversation_types: string;
};

export type SessionInfo = {
  id: string;
  device_label: string | null;
  created_at: string;
  last_seen_at: string;
  current: boolean;
  expired: boolean;
};

export type RealtimeEvent = {
  type: string;
  event_id?: string;
  tenant_id?: string;
  conversation_id?: string;
  data?: Record<string, unknown>;
};

export type Status = "connecting" | "online" | "offline";
