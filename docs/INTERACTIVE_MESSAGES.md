# Interactive Messages v1

Status: implemented 2026-12-16 · Shared contract frozen in
`contracts/interactive_message.v1.json` and `contracts/action_event.v1.json`
(the Agent Platform repository carries byte-identical copies in
`contracts/jsonschema/`).

## Message content

`Message.content` is a discriminated union on `type`:

- `text` v1 — unchanged legacy `{type:"text", version:1, text}`.
- `card` v1 — `{type:"card", version:1, title?, fallback_text, blocks[]}`.

`fallback_text` is mandatory and is used for chat-list preview, Push preview,
reply quotes, text-only channels and as the fallback for clients that cannot
render cards.

Allowed block types: `text`, `markdown`, `facts` (`label`/`value` pairs),
`source` (`title`, http(s) `url`, optional `snippet`), `divider`, `status`
(`pending|submitted|completed|failed|expired`), `actions` (1–10 buttons with
unique `id`, `label`, `style`, optional opaque `value`, optional `expires_at`).

The renderer (`frontend/src/card.tsx`) is declarative React only. It never uses
`dangerouslySetInnerHTML`, never executes HTML/JavaScript from card data, and
only allows http(s) links with `rel="noopener noreferrer"`.

## API

| Method / path | Purpose |
|---|---|
| `POST /api/v1/agent/conversations/{id}/messages` | Agent sends text **or** card (`content` union) |
| `POST /api/v1/tenants/{t}/conversations/{c}/messages/{m}/actions/{action_id}` | Human invokes a card action |
| `GET /api/v1/tenants/{t}/conversations/{c}/messages/{m}/actions` | Current actor's action states |
| `POST /api/v1/agent/conversations/{c}/messages/{m}/actions/{action_id}/status` | Agent updates `pending|submitted|completed|failed|expired` |

`POST .../actions/{action_id}` returns `{action, created}`. Repeated clicks by
the same actor return the existing invocation (no duplicate webhook); another
action on the same card is `409 action_already_used`; an expired action is
`409 action_expired`. Any actor only sees their own `action_states` in message
serialization.

Every action invocation is validated server-side against: authenticated user,
tenant membership, conversation membership, message belonging to the
conversation, the action existing in that message's card, the sender being an
active agent with an active conversation grant, and action expiry.

## Action lifecycle and realtime

`submitted` (set by Denvoy on click) → `pending` / `completed` / `failed` /
`expired` (set by the agent through the status API). Denvoy writes
`message_action_invocations` and broadcasts a `message.action_updated` WebSocket
event to the conversation; the client updates only the matching actor's state.
History/API reads include `action_states` for the viewer, so reloading,
re-login and another device see the same state.

## Outbound webhook

Denvoy emits a signed `message.action_invoked` webhook through the existing
durable outbox (`job action:{agent}:{invocation}`) with the frozen payload in
`contracts/action_event.v1.json`:

```json
{
  "schema_version": 1,
  "event": "message.action_invoked",
  "tenant_id": "…",
  "agent_id": "…",
  "conversation": {"id": "…", "type": "direct", "seq": "191"},
  "message": {"id": "…", "seq": "191", "action_id": "resolved", "value": {"token": "…"}},
  "actor": {"principal_id": "…", "type": "human", "display_name": "…"},
  "invocation": {"id": "…", "status": "submitted"},
  "grant_revision": 1
}
```

Signature semantics are unchanged (`X-Messenger-Signature`, timestamp ±5 min,
event id dedupe). Agent Platform verifies the opaque token; Denvoy never
interprets it.

## Push / preview

Push outbox payloads include `preview` (card `fallback_text` or text) and
`sender_name`; the worker sends a generic title plus that preview (max 180
chars). Messages still persist server-side and remain readable after Push is
offline.

## Tests

- `backend/tests/test_interactive_cards.py`: card persistence/history, malformed
  card rejection, action auth/idempotency/expiry, webhook payload, status update,
  cross-device state, push preview, generic non-HelpDesk agent card.
- Existing `backend/tests/` text and agent tests remain passing.
