import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { Conversation, Message, Status } from "../types";
import { fmtTime, titleOf } from "./Chats";

function dayLabel(iso: string): string {
  const d = new Date(iso);
  const today = new Date();
  if (d.toDateString() === today.toDateString()) return "Today";
  return d.toLocaleDateString(undefined, { weekday: "long", month: "short", day: "numeric" });
}

export function ConversationView({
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
  onLeave,
}: {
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
  onLeave: () => void;
}) {
  const [text, setText] = useState("");
  const [replyTo, setReplyTo] = useState<Message | null>(null);
  const [mentions, setMentions] = useState<{ principal_id: string; span_start: number; span_end: number }[]>([]);
  const [pickerOpen, setPickerOpen] = useState(false);
  const scroller = useRef<HTMLDivElement>(null);
  const atBottom = useRef(true);
  const [showJump, setShowJump] = useState(false);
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
    if (near) setShowJump(false);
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
          <button className="icon-btn" onClick={onToggleMute} title={conversation.muted ? "Unmute" : "Mute"}>
            {conversation.muted ? "🔕" : "🔔"}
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
          {status === "connecting" ? "Reconnecting…" : "You are offline. Messages will retry when the connection returns."}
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
                    <p>{m.content.text}</p>
                    <div className="meta">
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
    </section>
  );
}
