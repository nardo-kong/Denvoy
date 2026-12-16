import type { ReactNode } from "react";
import type { CardContent, CardBlock, Message, MessageContent, ActionState } from "./types";

export function messagePreview(message: Pick<Message, "content" | "preview"> | null | undefined): string {
  if (!message) return "";
  if (message.preview) return message.preview;
  if (message.content.type === "card") return message.content.fallback_text;
  return message.content.text;
}

function safeUrl(value: string): string | null {
  try {
    const url = new URL(value);
    return url.protocol === "http:" || url.protocol === "https:" ? url.toString() : null;
  } catch {
    return null;
  }
}

function inline(text: string): ReactNode[] {
  const out: ReactNode[] = [];
  const pattern = /(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\(https?:\/\/[^)\s]+\))/g;
  let last = 0;
  let match: RegExpExecArray | null;
  let key = 0;
  while ((match = pattern.exec(text)) !== null) {
    if (match.index > last) out.push(text.slice(last, match.index));
    const token = match[0];
    if (token.startsWith("**")) {
      out.push(<strong key={key++}>{token.slice(2, -2)}</strong>);
    } else if (token.startsWith("`")) {
      out.push(<code key={key++}>{token.slice(1, -1)}</code>);
    } else {
      const m = /^\[([^\]]+)\]\((.+)\)$/.exec(token);
      const href = m ? safeUrl(m[2]) : null;
      if (m && href) {
        out.push(
          <a key={key++} href={href} target="_blank" rel="noopener noreferrer">
            {m[1]}
          </a>
        );
      } else {
        out.push(token);
      }
    }
    last = match.index + token.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

function Markdown({ text }: { text: string }) {
  return (
    <div className="card-md">
      {text.split("\n").map((line, i) => {
        const heading = /^(#{1,3})\s+(.*)$/.exec(line);
        const bullet = /^[-*]\s+(.*)$/.exec(line);
        const numbered = /^(\d+[.)])\s+(.*)$/.exec(line);
        if (heading) return <div key={i} className="md-heading">{inline(heading[2])}</div>;
        if (bullet) return <div key={i} className="md-bullet">• {inline(bullet[1])}</div>;
        if (numbered) return <div key={i} className="md-bullet">{numbered[1]} {inline(numbered[2])}</div>;
        if (!line.trim()) return <div key={i} className="md-gap" />;
        return <div key={i}>{inline(line)}</div>;
      })}
    </div>
  );
}

function Block({
  block,
  states,
  busyAction,
  onAction,
}: {
  block: CardBlock;
  states: Record<string, ActionState>;
  busyAction: string | null;
  onAction?: (actionId: string) => void;
}) {
  switch (block.type) {
    case "text":
      return <p className="card-text">{block.text}</p>;
    case "markdown":
      return <Markdown text={block.text} />;
    case "facts":
      return (
        <dl className="card-facts">
          {block.items.map((item, i) => (
            <div key={`${item.label}-${i}`} className="card-fact">
              <dt>{item.label}</dt>
              <dd>{item.value}</dd>
            </div>
          ))}
        </dl>
      );
    case "source": {
      const href = safeUrl(block.url);
      return (
        <div className="card-source">
          <span className="source-label">Source</span>
          {href ? (
            <a href={href} target="_blank" rel="noopener noreferrer">
              {block.title}
            </a>
          ) : (
            <span>{block.title}</span>
          )}
          {block.snippet && <span className="source-snippet">{block.snippet}</span>}
        </div>
      );
    }
    case "divider":
      return <hr className="card-divider" />;
    case "status":
      return (
        <div className={`card-status status-${block.status}`}>
          <span>{block.label || block.status}</span>
        </div>
      );
    case "actions": {
      const anySubmitted = Object.values(states).some((st) =>
        ["submitted", "completed", "failed", "expired"].includes(st.status)
      );
      return (
        <div className="card-actions">
          {block.actions.map((action) => {
            const state = states[action.id];
            const disabled = !onAction || !!state || anySubmitted || busyAction === action.id;
            return (
              <button
                key={action.id}
                type="button"
                className={`card-action ${action.style}`}
                disabled={disabled}
                onClick={() => onAction?.(action.id)}
              >
                {action.label}
                {state && <span className="action-state"> · {state.status}</span>}
              </button>
            );
          })}
        </div>
      );
    }
    default:
      return null;
  }
}

export function CardRenderer({
  content,
  states = {},
  busyAction = null,
  onAction,
}: {
  content: CardContent;
  states?: Record<string, ActionState>;
  busyAction?: string | null;
  onAction?: (actionId: string) => void;
}) {
  return (
    <div className="dv-card">
      {content.title && <div className="card-title">{content.title}</div>}
      {content.blocks.map((block, i) => (
        <Block key={i} block={block} states={states} busyAction={busyAction} onAction={onAction} />
      ))}
    </div>
  );
}

export function isCardContent(content: MessageContent): content is CardContent {
  return content.type === "card";
}
