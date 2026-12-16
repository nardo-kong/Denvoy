import { useMemo, useState } from "react";
import type { Conversation } from "../types";
import { messagePreview } from "../card";

function fmtTime(iso: string): string {
  const date = new Date(iso);
  const now = new Date();
  if (date.toDateString() === now.toDateString()) {
    return date.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
  }
  const days = Math.floor((now.getTime() - date.getTime()) / 86400000);
  if (days < 7) return date.toLocaleDateString(undefined, { weekday: "short" });
  return date.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

function titleOf(c: Conversation, selfPrincipal: string): string {
  if (c.title) return c.title;
  const others = (c.members ?? []).filter((m) => m.principal_id !== selfPrincipal);
  if (others.length === 1) return others[0].display_name;
  return "Direct message";
}

export function Chats({
  conversations,
  activeId,
  selfPrincipal,
  onOpen,
  onNewChat,
  loading,
  showArchived,
  onToggleArchived,
  hasMore,
  loadingMore,
  onLoadMore,
}: {
  conversations: Conversation[];
  activeId: string | null;
  selfPrincipal: string;
  onOpen: (id: string) => void;
  onNewChat: () => void;
  loading: boolean;
  showArchived: boolean;
  onToggleArchived: () => void;
  hasMore: boolean;
  loadingMore: boolean;
  onLoadMore: () => void;
}) {
  const [query, setQuery] = useState("");
  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    const visible = conversations.filter((c) => (showArchived ? true : !c.archived));
    if (!q) return visible;
    return visible.filter((c) => titleOf(c, selfPrincipal).toLowerCase().includes(q));
  }, [conversations, query, selfPrincipal, showArchived]);

  return (
    <div className="list-pane">
      <div className="pane-head">
        <h2>Chats</h2>
        <button
          className={`icon-btn ${showArchived ? "active-soft" : ""}`}
          onClick={onToggleArchived}
          aria-label="Toggle archived conversations"
          title="Show archived"
        >
          🗄
        </button>
        <button className="icon-btn" onClick={onNewChat} aria-label="New conversation" title="New conversation">
          +
        </button>
      </div>
      <div className="search-wrap">
        <input
          className="search"
          placeholder="Search your conversations"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          aria-label="Search conversations"
        />
      </div>
      <div className="conv-list" role="list">
        {loading && <div className="empty">Loading conversations…</div>}
        {!loading && filtered.length === 0 && (
          <div className="empty">
            <p>No conversations yet.</p>
            <button className="secondary" onClick={onNewChat}>
              Start a chat
            </button>
          </div>
        )}
        {filtered.map((c) => {
          const last = c.last_message;
          const isAgent = last?.sender.kind === "agent";
          return (
            <button
              key={c.id}
              className={`conv-row ${activeId === c.id ? "active" : ""}`}
              onClick={() => onOpen(c.id)}
              role="listitem"
            >
              <span className={`avatar ${c.kind === "group" ? "group" : ""}`} aria-hidden>
                {titleOf(c, selfPrincipal).slice(0, 1).toUpperCase()}
              </span>
              <span className="conv-main">
                <span className="conv-top">
                  <span className="conv-title">{titleOf(c, selfPrincipal)}</span>
                  <span className="conv-time">{fmtTime(c.last_activity_at)}</span>
                </span>
                <span className="conv-sub">
                  <span className={`preview ${isAgent ? "agent" : ""}`}>
                    {last ? `${isAgent ? "AI · " : ""}${last.sender.display_name}: ${messagePreview(last)}` : "No messages yet"}
                  </span>
                  {c.unread_count > 0 && <span className="badge">{c.unread_count}</span>}
                  {c.muted && <span className="muted-dot" title="Muted" />}
                </span>
              </span>
            </button>
          );
        })}
        {hasMore && !query && (
          <button className="secondary load-more" onClick={onLoadMore} disabled={loadingMore}>
            {loadingMore ? "Loading…" : "Load more"}
          </button>
        )}
      </div>
    </div>
  );
}

export { titleOf, fmtTime };
