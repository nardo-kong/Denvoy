import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, api } from "./api";
import { Admin } from "./components/Admin";
import { Chats } from "./components/Chats";
import { Contacts } from "./components/Contacts";
import { ConversationView } from "./components/Conversation";
import { Login } from "./components/Login";
import { Profile } from "./components/Profile";
import { getPushState, registerServiceWorker, enablePush, disablePush, type PushState } from "./pwa";
import { Realtime } from "./realtime";
import type {
  AgentInfo,
  Contact,
  Conversation,
  Me,
  Member,
  Message,
  RealtimeEvent,
  SessionInfo,
  Status,
  Tenant,
} from "./types";

type View = "chats" | "contacts" | "profile" | "admin";
const STORAGE_TENANT = "dv_tenant";
const AUTH_EPOCH = "dv_auth_epoch";

function inviteFromUrl(key: "invite" | "reset"): string | null {
  return new URLSearchParams(location.search).get(key);
}

export default function App() {
  const [me, setMe] = useState<Me | null | "loading">("loading");
  const [tenant, setTenant] = useState<Tenant | null>(null);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [contacts, setContacts] = useState<Contact[]>([]);
  const [agents, setAgents] = useState<AgentInfo[]>([]);
  const [sessions, setSessions] = useState<SessionInfo[]>([]);
  const [active, setActive] = useState<(Conversation & { members: Member[] }) | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [hasMore, setHasMore] = useState(false);
  const [view, setView] = useState<View>("chats");
  const [status, setStatus] = useState<Status>("connecting");
  const [pushState, setPushState] = useState<PushState>("unsupported");
  const [toast, setToast] = useState<string | null>(null);
  const [listLoading, setListLoading] = useState(false);

  const rt = useRef<Realtime | null>(null);
  const activeRef = useRef<string | null>(null);
  const tenantRef = useRef<Tenant | null>(null);
  const meRef = useRef<Me | null>(null);
  const loadedConvs = useRef<Set<string>>(new Set());
  const messagesRef = useRef<Message[]>([]);

  useEffect(() => {
    activeRef.current = active?.id ?? null;
  }, [active]);
  useEffect(() => {
    tenantRef.current = tenant;
  }, [tenant]);
  useEffect(() => {
    if (me && me !== "loading") meRef.current = me;
  }, [me]);
  useEffect(() => {
    messagesRef.current = messages;
  }, [messages]);

  const showToast = useCallback((text: string) => {
    setToast(text);
    window.setTimeout(() => setToast(null), 4000);
  }, []);

  const refreshSessions = useCallback(async () => {
    try {
      setSessions((await api.sessions()).items);
    } catch {
      /* non-critical */
    }
  }, []);

  const loadMe = useCallback(async () => {
    try {
      const data = await api.me();
      setMe(data);
      const stored = localStorage.getItem(STORAGE_TENANT);
      const chosen = data.tenants.find((t) => t.id === stored) ?? data.tenants[0] ?? null;
      setTenant(chosen);
    } catch {
      setMe(null);
    }
  }, []);

  const loadConversations = useCallback(async (t: Tenant) => {
    setListLoading(true);
    try {
      const data = await api.conversations(t.id);
      setConversations(data.items);
    } catch (err) {
      if (err instanceof ApiError && err.code !== "unauthenticated") showToast("Could not load conversations");
    } finally {
      setListLoading(false);
    }
  }, [showToast]);

  const openConversation = useCallback(
    async (id: string) => {
      const t = tenantRef.current;
      if (!t) return;
      setView("chats");
      try {
        const [detail, history] = await Promise.all([
          api.conversation(t.id, id),
          api.messages(t.id, id),
        ]);
        setActive(detail.conversation);
        setMessages(history.items);
        setHasMore(history.has_more);
        loadedConvs.current.add(id);
        if (history.high_water_seq && Number(history.high_water_seq) > 0 && document.visibilityState === "visible") {
          await api.readState(t.id, id, Number(history.high_water_seq)).catch(() => undefined);
          setConversations((prev) =>
            prev.map((c) =>
              c.id === id ? { ...c, last_read_seq: Number(history.high_water_seq), unread_count: 0 } : c
            )
          );
        }
      } catch (err) {
        showToast(err instanceof ApiError ? err.message : "Could not open conversation");
      }
    },
    [showToast]
  );

  const markRead = useCallback(async (convId: string, seq: number) => {
    const t = tenantRef.current;
    if (!t) return;
    await api.readState(t.id, convId, seq).catch(() => undefined);
    setConversations((prev) => prev.map((c) => (c.id === convId ? { ...c, unread_count: 0, last_read_seq: seq } : c)));
  }, []);

  const onRealtimeEvent = useCallback(
    (event: RealtimeEvent) => {
      const t = tenantRef.current;
      if (!t) return;
      const data = event.data as Record<string, unknown> | undefined;
      if (event.type === "message.created" && data?.message) {
        const message = data.message as Message;
        const convId = message.conversation_id;
        const isActive = activeRef.current === convId;
        setMessages((prev) => {
          if (!isActive || prev.some((m) => m.id === message.id)) return prev;
          return [...prev, message];
        });
        setConversations((prev) => {
          const idx = prev.findIndex((c) => c.id === convId);
          const update: Partial<Conversation> = {
            last_message: message,
            last_activity_at: message.created_at,
            unread_count: isActive ? 0 : undefined,
          };
          if (idx === -1) {
            void loadConversations(t);
            return prev;
          }
          const copy = [...prev];
          const conv = { ...copy[idx], ...update };
          conv.unread_count = isActive ? 0 : conv.unread_count + (message.sender.principal_id === t.principal_id ? 0 : 1);
          copy[idx] = conv;
          copy.sort((a, b) => (a.last_activity_at < b.last_activity_at ? 1 : -1));
          return copy;
        });
        if (isActive && message.sender.principal_id !== t.principal_id && document.visibilityState === "visible") {
          void markRead(convId, Number(message.seq));
        }
        if (!isActive && message.sender.principal_id !== t.principal_id && document.visibilityState === "visible") {
          showToast(`${message.sender.display_name}: ${message.content.text.slice(0, 60)}`);
        }
        return;
      }
      if (event.type === "read.updated" && data && data.principal_id === t.principal_id) {
        setConversations((prev) =>
          prev.map((c) =>
            c.id === event.conversation_id
              ? { ...c, last_read_seq: Number(data.last_read_seq), unread_count: 0 }
              : c
          )
        );
        return;
      }
      if (event.type === "access.revoked" && data?.principal_id === t.principal_id) {
        setConversations((prev) => prev.filter((c) => c.id !== event.conversation_id));
        if (activeRef.current === event.conversation_id) {
          setActive(null);
          setMessages([]);
          showToast("You no longer have access to that conversation");
        }
        return;
      }
      if (event.type === "conversation.updated" || event.type === "member.changed") {
        void loadConversations(t);
        const id = activeRef.current;
        if (id && event.conversation_id === id) {
          void api
            .conversation(t.id, id)
            .then((d) => setActive(d.conversation))
            .catch(() => undefined);
        }
      }
    },
    [loadConversations, markRead, showToast]
  );

  // Boot: resolve session.
  useEffect(() => {
    void registerServiceWorker();
    void loadMe();
    const onUnauthorized = () => {
      rt.current?.close();
      if (meRef.current) {
        localStorage.setItem(AUTH_EPOCH, String(Date.now()));
        window.location.replace("/");
        return;
      }
      setMe(null);
      setTenant(null);
      setActive(null);
    };
    const onStorage = (event: StorageEvent) => {
      if (event.key === AUTH_EPOCH) window.location.reload();
    };
    window.addEventListener("dv-unauthorized", onUnauthorized);
    window.addEventListener("storage", onStorage);
    return () => {
      window.removeEventListener("dv-unauthorized", onUnauthorized);
      window.removeEventListener("storage", onStorage);
    };
  }, [loadMe]);

  // Tenant scope: load data and open realtime.
  useEffect(() => {
    if (!tenant || !me || me === "loading") return;
    let cancelled = false;
    setActive(null);
    setMessages([]);
    setConversations([]);
    setContacts([]);
    setAgents([]);
    setSessions([]);
    setView("chats");
    void loadConversations(tenant);
    void api.contacts(tenant.id).then((r) => !cancelled && setContacts(r.items)).catch(() => undefined);
    void api.agents(tenant.id).then((r) => !cancelled && setAgents(r.items)).catch(() => undefined);
    void refreshSessions();
    void getPushState().then((s) => !cancelled && setPushState(s)).catch(() => undefined);

    rt.current?.close();
    const conn = new Realtime();
    rt.current = conn;
    conn.connect(tenant.id, { onEvent: onRealtimeEvent, onStatus: setStatus });
    return () => {
      cancelled = true;
      conn.close();
    };
  }, [tenant, me, loadConversations, onRealtimeEvent, refreshSessions]);

  // Reconciliation: NOTIFY is only a wake-up; poll durable state while visible.
  useEffect(() => {
    if (!tenant) return;
    const timer = window.setInterval(async () => {
      if (document.visibilityState !== "visible") return;
      void loadConversations(tenant);
      const id = activeRef.current;
      if (!id) return;
      const current = messagesRef.current.filter((m) => !m.localStatus && m.seq !== "0");
      const lastSeq = current.length ? Number(current[current.length - 1].seq) : 0;
      try {
        const page = await api.messages(tenant.id, id, lastSeq || undefined);
        if (page.items.length) {
          setMessages((prev) => {
            const seen = new Set(prev.map((m) => m.id));
            return [...prev, ...page.items.filter((m) => !seen.has(m.id))];
          });
        }
      } catch {
        /* the socket and next poll will retry */
      }
    }, 30000);
    return () => window.clearInterval(timer);
  }, [tenant, loadConversations]);

  // Service worker notification clicks open the conversation.
  useEffect(() => {
    const handler = (e: MessageEvent) => {
      if (e.data?.type === "notification-click" && e.data.conversationId) void openConversation(e.data.conversationId);
    };
    navigator.serviceWorker?.addEventListener("message", handler);
    const params = new URLSearchParams(location.search);
    const target = params.get("conversation");
    if (target && me && me !== "loading" && tenant) {
      void openConversation(target);
      history.replaceState({}, "", location.pathname);
    }
    return () => navigator.serviceWorker?.removeEventListener("message", handler);
  }, [me, tenant, openConversation]);

  async function handleSend(
    text: string,
    mentions: { principal_id: string; span_start: number; span_end: number }[],
    replyTo: string | null
  ) {
    const t = tenantRef.current;
    if (!t || !active) return;
    const clientId = crypto.randomUUID();
    const optimistic: Message = {
      id: `local-${clientId}`,
      conversation_id: active.id,
      seq: "0",
      sender: { principal_id: t.principal_id, kind: "human", display_name: me && me !== "loading" ? me.display_name : "You" },
      client_message_id: clientId,
      content: { type: "text", version: 1, text },
      mentions: mentions.map((m) => ({ principal_id: m.principal_id })),
      reply_to_message_id: replyTo,
      created_at: new Date().toISOString(),
      localStatus: "sending",
    };
    setMessages((prev) => [...prev, optimistic]);
    if (replyTo) {
      const quoted = messages.find((m) => m.id === replyTo);
      if (quoted)
        optimistic.reply_to = {
          id: quoted.id,
          seq: quoted.seq,
          sender_principal_id: quoted.sender.principal_id,
          text: quoted.content.text,
        };
    }
    try {
      const res = await api.send(t.id, active.id, {
        client_message_id: clientId,
        content: { type: "text", version: 1, text },
        mentions,
        reply_to_message_id: replyTo,
      });
      setMessages((prev) => prev.map((m) => (m.client_message_id === clientId ? res.message : m)));
      setConversations((prev) => {
        const idx = prev.findIndex((c) => c.id === active.id);
        if (idx === -1) return prev;
        const copy = [...prev];
        copy[idx] = { ...copy[idx], last_message: res.message, last_activity_at: res.message.created_at };
        return copy.sort((a, b) => (a.last_activity_at < b.last_activity_at ? 1 : -1));
      });
      if (document.visibilityState === "visible") void markRead(active.id, Number(res.message.seq));
    } catch (err) {
      setMessages((prev) =>
        prev.map((m) => (m.client_message_id === clientId ? { ...m, localStatus: "failed" } : m))
      );
      showToast(err instanceof ApiError ? err.message : "Message failed to send");
    }
  }

  async function retry(message: Message) {
    const t = tenantRef.current;
    if (!t || !active) return;
    setMessages((prev) =>
      prev.map((m) => (m.client_message_id === message.client_message_id ? { ...m, localStatus: "sending" } : m))
    );
    try {
      const res = await api.send(t.id, active.id, {
        client_message_id: message.client_message_id,
        content: message.content,
        mentions: message.mentions.map((m) => ({ principal_id: m.principal_id })),
        reply_to_message_id: message.reply_to_message_id,
      });
      setMessages((prev) => prev.map((m) => (m.client_message_id === message.client_message_id ? res.message : m)));
    } catch {
      setMessages((prev) =>
        prev.map((m) => (m.client_message_id === message.client_message_id ? { ...m, localStatus: "failed" } : m))
      );
    }
  }

  async function loadEarlier() {
    const t = tenantRef.current;
    if (!t || !active || messages.length === 0) return;
    const firstSeq = Number(messages[0].seq);
    if (!firstSeq) return;
    const page = await api.messages(t.id, active.id, firstSeq);
    setMessages((prev) => [...page.items, ...prev]);
    setHasMore(page.has_more);
  }

  async function startDM(principalId: string) {
    const t = tenantRef.current;
    if (!t) return;
    try {
      const res = await api.createDirect(t.id, principalId);
      rt.current?.resync();
      await loadConversations(t);
      await openConversation(res.conversation.id);
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : "Could not start conversation");
    }
  }

  async function createGroup(title: string, memberIds: string[]) {
    const t = tenantRef.current;
    if (!t) return;
    try {
      const res = await api.createGroup(t.id, title, memberIds);
      await loadConversations(t);
      setView("chats");
      await openConversation(res.conversation.id);
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : "Could not create group");
    }
  }

  async function switchTenant(id: string) {
    if (!me || me === "loading") return;
    const next = me.tenants.find((x) => x.id === id);
    if (!next) return;
    localStorage.setItem(STORAGE_TENANT, id);
    localStorage.setItem(AUTH_EPOCH, String(Date.now()));
    rt.current?.close();
    window.location.replace("/");
  }

  async function logout() {
    await api.logout().catch(() => undefined);
    rt.current?.close();
    localStorage.setItem(AUTH_EPOCH, String(Date.now()));
    window.location.replace("/");
  }

  if (me === "loading") {
    return <div className="boot">Loading Denvoy…</div>;
  }
  if (!me) {
    return (
      <Login
        inviteToken={inviteFromUrl("invite")}
        resetToken={inviteFromUrl("reset")}
        onDone={() => {
          localStorage.setItem(AUTH_EPOCH, String(Date.now()));
          window.location.replace("/");
        }}
      />
    );
  }
  if (!tenant) {
    return (
      <div className="boot">
        <p>Your account is not a member of any organisation yet.</p>
        <p className="muted small">Ask your administrator for an invitation.</p>
      </div>
    );
  }

  const isAdmin = tenant.role === "admin";
  const activeMemberCount = active?.members?.length ?? 0;

  return (
    <div className={`app-shell ${active ? "chat-open" : ""}`}>
      <aside className="side">
        <header className="brand-bar">
          <span className="brand-mark small" aria-hidden>
            <span />
          </span>
          <span className="brand-name">Denvoy</span>
          <span className="tenant-chip" title={tenant.name}>
            {tenant.name}
          </span>
          <span className={`dot ${status}`} title={status} />
        </header>

        {view !== "chats" && <div className="side-scroll">{renderSide(me, tenant)}</div>}
        {view === "chats" && <Chats conversations={conversations} activeId={active?.id ?? null} selfPrincipal={tenant.principal_id} onOpen={openConversation} onNewChat={() => setView("contacts")} loading={listLoading} />}

        <nav className="tabbar">
          <button className={view === "chats" ? "active" : ""} onClick={() => setView("chats")}>
            Chats
          </button>
          <button className={view === "contacts" ? "active" : ""} onClick={() => setView("contacts")}>
            Contacts
          </button>
          <button className={view === "profile" ? "active" : ""} onClick={() => setView("profile")}>
            Profile
          </button>
        </nav>
      </aside>

      <main className="main">
        {active ? (
          <ConversationView
            conversation={active}
            messages={messages}
            selfPrincipal={tenant.principal_id}
            status={status}
            hasMore={hasMore}
            onBack={() => {
              setActive(null);
              setMessages([]);
            }}
            onSend={handleSend}
            onRetry={retry}
            onLoadEarlier={loadEarlier}
            onToggleMute={async () => {
              if (!active) return;
              await api.preferences(tenant.id, active.id, { muted: !active.muted });
              setActive({ ...active, muted: !active.muted });
              await loadConversations(tenant);
            }}
            onLeave={async () => {
              if (!active) return;
              if (!confirm("Leave this group? You will lose access to its history.")) return;
              try {
                await api.removeMember(tenant.id, active.id, tenant.principal_id);
                setActive(null);
                await loadConversations(tenant);
              } catch (err) {
                showToast(err instanceof ApiError ? err.message : "Could not leave the group");
              }
            }}
          />
        ) : (
          <div className="placeholder">
            <div className="placeholder-inner">
              <div className="brand-mark large" aria-hidden>
                <span />
              </div>
              <h2>Select a conversation</h2>
              <p className="muted">
                {activeMemberCount ? "" : "Your chats are private to each conversation and organisation."}
              </p>
              <button className="secondary" onClick={() => setView("contacts")}>
                Start a new chat
              </button>
            </div>
          </div>
        )}
      </main>

      {toast && (
        <div className="toast" role="status">
          {toast}
        </div>
      )}
    </div>
  );

  function renderSide(me: Me, tenant: Tenant) {
    if (view === "contacts") {
      return (
        <>
          <Contacts
            contacts={contacts}
            agents={agents}
            isAdmin={isAdmin}
            onStartDM={startDM}
            onCreateGroup={createGroup}
            onAdmin={() => setView("admin")}
          />
          <div className="side-note">
            <button className="link" onClick={() => setView("chats")}>
              ‹ Back to chats
            </button>
          </div>
        </>
      );
    }
    if (view === "profile") {
      return (
        <>
          <Profile
            me={me}
            tenant={tenant}
            tenants={me.tenants}
            sessions={sessions}
            pushState={pushState}
            status={status}
            onSwitchTenant={switchTenant}
            onLogout={logout}
            onRevokeSession={async (id) => {
              await api.revokeSession(id);
              await refreshSessions();
            }}
            onRevokeAll={async () => {
              await api.revokeAll();
              setMe(null);
            }}
            onEnablePush={async () => {
              const next = await enablePush(tenant.id);
              setPushState(next);
              if (next !== "subscribed") showToast("Notifications were not enabled");
            }}
            onDisablePush={async () => {
              await disablePush(tenant.id);
              setPushState(await getPushState());
            }}
            onTestPush={async () => {
              try {
                await api.pushTest(tenant.id);
                showToast("Test notification queued");
              } catch (err) {
                showToast(err instanceof ApiError ? err.message : "Could not queue test");
              }
            }}
          />
          <div className="side-note">
            <button className="link" onClick={() => setView("chats")}>
              ‹ Back to chats
            </button>
          </div>
        </>
      );
    }
    if (view === "admin") {
      return (
        <Admin
          tenantId={tenant.id}
          conversations={conversations}
          onBack={() => {
            setView("contacts");
            void loadConversations(tenant);
          }}
        />
      );
    }
    return null;
  }
}
