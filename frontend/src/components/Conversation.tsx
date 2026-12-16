import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { ApiError, api } from "../api";
import type { Contact, Conversation, Message, Status } from "../types";
import { fmtTime, titleOf } from "./Chats";
import { CardRenderer, isCardContent } from "../card";

function dayLabel(iso: string): string {
  const d = new Date(iso);
  const today = new Date();
  if (d.toDateString() === today.toDateString()) return "Today";
  return d.toLocaleDateString(undefined, { weekday: "long", month: "short", day: "numeric" });
}

export function ConversationView({
  tenantId,
  candidates,
  onRefresh,
  conversation,
  messages,
  selfPrincipal,
  status,
  hasMore,
  onBack,
  onSend,
  onRetry,
  onLoadEarlier,
  onToggleMute,
  onToggleArchive,
  onLeave,
  onRead,
  onAction,
  actionBusy,
}: {
  tenantId: string;
  candidates: Contact[];
  onRefresh: () => void;
  conversation: Conversation;
  messages: Message[];
  selfPrincipal: string;
  status: Status;
  hasMore: boolean;
  onBack: () => void;
  onSend: (text: string, mentions: { principal_id: string; span_start: number; span_end: number }[], replyTo: string | null) => void;
  onRetry: (message: Message) => void;
  onLoadEarlier: () => void;
  onToggleMute: () => void;
  onToggleArchive: () => void;
  onLeave: () => void;
  onRead: (seq: number) => void;
  onAction: (message: Message, actionId: string) => void;
  actionBusy?: string | null;
}) {
  const [text, setText] = useState("");
  const [replyTo, setReplyTo] = useState<Message | null>(null);
  const [mentions, setMentions] = useState<{ principal_id: string; span_start: number; span_end: number }[]>([]);
  const [pickerOpen, setPickerOpen] = useState(false);
  const scroller = useRef<HTMLDivElement>(null);
  const atBottom = useRef(true);
  const [showJump, setShowJump] = useState(false);
  const [panelOpen, setPanelOpen] = useState(false);
  const [rename, setRename] = useState("");
  const [transferId, setTransferId] = useState("");
  const [panelError, setPanelError] = useState<string | null>(null);
  const textarea = useRef<HTMLTextAreaElement>(null);

  const title = titleOf(conversation, selfPrincipal);
  const members = conversation.members ?? [];

  const grouped = useMemo(() => {
    const out: { day: string; items: Message[] }[] = [];
    for (const m of messages) {
      const day = dayLabel(m.created_at);
      const last = out[out.length - 1];
      if (last && last.day === day) last.items.push(m);
      else out.push({ day, items: [m] });
    }
    return out;
  }, [messages]);

  useLayoutEffect(() => {
    const el = scroller.current;
    if (!el) return;
    if (atBottom.current) el.scrollTop = el.scrollHeight;
    else setShowJump(true);
  }, [messages.length]);

  useEffect(() => {
    if (!atBottom.current || document.visibilityState !== "visible") return;
    const latest = messages.filter((m) => !m.localStatus && m.seq !== "0").at(-1);
    if (latest) onRead(Number(latest.seq));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [messages.length, conversation.id]);

  useEffect(() => {
    setText("");
    setReplyTo(null);
    setMentions([]);
    setPickerOpen(false);
    atBottom.current = true;
  }, [conversation.id]);

  function onScroll() {
    const el = scroller.current;
    if (!el) return;
    const near = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
    atBottom.current = near;
    if (near) {
      setShowJump(false);
      const latest = messages.filter((m) => !m.localStatus && m.seq !== "0").at(-1);
      if (latest) onRead(Number(latest.seq));
    }
    if (el.scrollTop < 40 && hasMore) onLoadEarlier();
  }

  function insertMention(memberId: string, name: string) {
    const ta = textarea.current;
    const start = ta?.selectionStart ?? text.length;
    const insert = `@${name} `;
    const next = text.slice(0, start) + insert + text.slice(ta?.selectionEnd ?? text.length);
    setText(next);
    setMentions((prev) => [
      ...prev.filter((m) => m.principal_id !== memberId),
      { principal_id: memberId, span_start: start, span_end: start + insert.length },
    ]);
    setPickerOpen(false);
    requestAnimationFrame(() => ta?.focus());
  }

  function submit() {
    const value = text.trim();
    if (!value) return;
    const validMentions = mentions.filter((m) => m.span_end <= text.length);
    onSend(text, validMentions, replyTo?.id ?? null);
    setText("");
    setMentions([]);
    setReplyTo(null);
    atBottom.current = true;
    requestAnimationFrame(() => {
      const el = scroller.current;
      if (el) el.scrollTop = el.scrollHeight;
    });
  }

  function onKeyDown(e: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      submit();
    }
  }

  return (
    <section className="conv-pane">
      <header className="conv-head">
        <button className="icon-btn back" onClick={onBack} aria-label="Back to chats">
          ‹
        </button>
        <div className="conv-head-text">
          <strong>{title}</strong>
          <span className="muted small">
            {conversation.kind === "group" ? `${members.length} members` : "Direct message"}
            {conversation.muted ? " · muted" : ""}
          </span>
        </div>
        <div className="conv-head-actions">
          {conversation.kind === "group" && (
            <button
              className="icon-btn"
              onClick={() => {
                setRename(conversation.title ?? "");
                setPanelOpen(true);
              }}
              title="Group details"
            >
              ⋯
            </button>
          )}
          <button className="icon-btn" onClick={onToggleMute} title={conversation.muted ? "Unmute" : "Mute"}>
            {conversation.muted ? "🔕" : "🔔"}
          </button>
          <button className="icon-btn" onClick={onToggleArchive} title="Archive">
            🗄
          </button>
          {conversation.kind === "group" && (
            <button className="icon-btn" onClick={onLeave} title="Leave group">
              ⎋
            </button>
          )}
        </div>
      </header>

      {status !== "online" && (
        <div className={`conn-banner ${status}`}>
          {status === "connecting" ? "Reconnecting…" : "You are offline. Reconnect, then retry any message that failed to send."}
        </div>
      )}

      <div className="messages" ref={scroller} onScroll={onScroll}>
        {hasMore && (
          <div className="load-more">
            <button className="link" onClick={onLoadEarlier}>
              Load earlier messages
            </button>
          </div>
        )}
        {grouped.map((group) => (
          <div key={group.day}>
            <div className="day-sep">
              <span>{group.day}</span>
            </div>
            {group.items.map((m) => {
              const mine = m.sender.principal_id === selfPrincipal;
              return (
                <div key={m.id} className={`msg-row ${mine ? "mine" : ""}`}>
                  {!mine && conversation.kind === "group" && (
                    <div className="msg-sender">{m.sender.display_name}</div>
                  )}
                  <div className={`bubble ${mine ? "mine" : ""} ${m.sender.kind === "agent" ? "agent" : ""}`}>
                    {m.reply_to && (
                      <div className="quoted">
                        <strong>{m.reply_to.sender_principal_id === selfPrincipal ? "You" : "Reply"}</strong>
                        <span>
                          {m.reply_to.unavailable || !m.reply_to.text
                            ? "Original message unavailable"
                            : m.reply_to.text.length > 90
                              ? `${m.reply_to.text.slice(0, 90)}…`
                              : m.reply_to.text}
                        </span>
                      </div>
                    )}
                    {m.sender.kind === "agent" && <span className="ai-tag">AI</span>}
                    {isCardContent(m.content) ? (
                      <CardRenderer
                        content={m.content}
                        states={m.action_states ?? {}}
                        busyAction={actionBusy ?? null}
                        onAction={(actionId) => onAction(m, actionId)}
                      />
                    ) : (
                      <p>{m.content.text}</p>
                    )}
                    <div className="meta">
                      {mine &&
                        conversation.kind === "direct" &&
                        members.some(
                          (member) =>
                            member.principal_id !== selfPrincipal &&
                            (member.last_read_seq ?? 0) >= Number(m.seq)
                        ) && <span className="read-flag">Read</span>}
                      <span>{fmtTime(m.created_at)}</span>
                      {mine && m.localStatus === "sending" && <span> · sending</span>}
                      {mine && m.localStatus === "failed" && (
                        <button className="retry" onClick={() => onRetry(m)}>
                          failed · retry
                        </button>
                      )}
                    </div>
                  </div>
                  <button
                    className="reply-action"
                    onClick={() => setReplyTo(m)}
                    aria-label={`Reply to ${m.sender.display_name}`}
                    title="Reply"
                  >
                    ↩
                  </button>
                </div>
              );
            })}
          </div>
        ))}
        {messages.length === 0 && <div className="empty chat-empty">Say hello. Messages are private to this conversation.</div>}
      </div>

      {showJump && (
        <button
          className="jump"
          onClick={() => {
            const el = scroller.current;
            if (el) el.scrollTop = el.scrollHeight;
            atBottom.current = true;
            setShowJump(false);
          }}
        >
          New messages ↓
        </button>
      )}

      <footer className="composer">
        {replyTo && (
          <div className="reply-bar">
            <span>
              Replying to <strong>{replyTo.sender.display_name}</strong>
            </span>
            <button className="link" onClick={() => setReplyTo(null)}>
              cancel
            </button>
          </div>
        )}
        {mentions.length > 0 && (
          <div className="mention-note small muted">
            Mentioning {mentions.length} member{mentions.length > 1 ? "s" : ""} (verified by picker)
          </div>
        )}
        <div className="composer-row">
          <button
            className="icon-btn"
            onClick={() => setPickerOpen((v) => !v)}
            aria-label="Mention a member"
            title="Mention"
          >
            @
          </button>
          <textarea
            ref={textarea}
            rows={1}
            value={text}
            placeholder="Message…"
            onChange={(e) => setText(e.target.value)}
            onKeyDown={onKeyDown}
            maxLength={8000}
          />
          <button className="send" onClick={submit} disabled={!text.trim()} aria-label="Send message">
            Send
          </button>
        </div>
        {pickerOpen && (
          <div className="mention-picker">
            {members
              .filter((m) => m.principal_id !== selfPrincipal)
              .map((m) => (
                <button key={m.principal_id} onClick={() => insertMention(m.principal_id, m.display_name)}>
                  {m.display_name}
                  {m.kind === "agent" && <span className="ai-tag">AI</span>}
                </button>
              ))}
          </div>
        )}
      </footer>

      {panelOpen && (
        <div className="modal-backdrop" onClick={() => setPanelOpen(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <h3>Group details</h3>
              <button className="icon-btn" onClick={() => setPanelOpen(false)} aria-label="Close">
                ×
              </button>
            </div>
            {panelError && <div className="form-error">{panelError}</div>}
            <label>
              Group name
              <div className="row">
                <input value={rename} onChange={(e) => setRename(e.target.value)} maxLength={80} />
                <button
                  className="secondary small"
                  disabled={!rename.trim()}
                  onClick={async () => {
                    try {
                      await api.patchConversation(tenantId, conversation.id, { title: rename.trim() });
                      onRefresh();
                    } catch (err) {
                      setPanelError(err instanceof ApiError ? err.message : "Could not rename");
                    }
                  }}
                >
                  Save
                </button>
              </div>
            </label>
            <div className="member-list">
              {members.map((m) => (
                <div key={m.principal_id} className="member-row">
                  <span>
                    {m.display_name} {m.role === "owner" && <span className="role-tag">owner</span>}
                    {m.kind === "agent" && <span className="ai-tag">AI</span>}
                  </span>
                  {m.principal_id !== selfPrincipal && (
                    <button
                      className="link"
                      onClick={async () => {
                        try {
                          await api.removeMember(tenantId, conversation.id, m.principal_id);
                          onRefresh();
                        } catch (err) {
                          setPanelError(err instanceof ApiError ? err.message : "Could not remove member");
                        }
                      }}
                    >
                      Remove
                    </button>
                  )}
                </div>
              ))}
            </div>
            <label>
              Add members
              <select
                value=""
                onChange={async (e) => {
                  const pid = e.target.value;
                  if (!pid) return;
                  try {
                    await api.addMembers(tenantId, conversation.id, [pid]);
                    onRefresh();
                  } catch (err) {
                    setPanelError(err instanceof ApiError ? err.message : "Could not add member");
                  }
                }}
              >
                <option value="">Select a contact…</option>
                {candidates
                  .filter((c) => c.kind === "human" && !members.some((m) => m.principal_id === c.principal_id))
                  .map((c) => (
                    <option key={c.principal_id} value={c.principal_id}>
                      {c.display_name}
                    </option>
                  ))}
              </select>
            </label>
            <label>
              Transfer ownership
              <div className="row">
                <select value={transferId} onChange={(e) => setTransferId(e.target.value)}>
                  <option value="">Select member…</option>
                  {members
                    .filter((m) => m.principal_id !== conversation.owner_principal_id)
                    .map((m) => (
                      <option key={m.principal_id} value={m.principal_id}>
                        {m.display_name}
                      </option>
                    ))}
                </select>
                <button
                  className="secondary small"
                  disabled={!transferId}
                  onClick={async () => {
                    try {
                      await api.patchConversation(tenantId, conversation.id, { owner_principal_id: transferId });
                      setTransferId("");
                      onRefresh();
                    } catch (err) {
                      setPanelError(err instanceof ApiError ? err.message : "Could not transfer ownership");
                    }
                  }}
                >
                  Transfer
                </button>
              </div>
            </label>
            <button className="link danger" onClick={onLeave}>
              Leave group
            </button>
          </div>
        </div>
      )}
    </section>
  );
}
