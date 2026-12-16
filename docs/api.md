# API overview (P0)

The FastAPI OpenAPI document is authoritative: `/api/docs` and
`/api/openapi.json` are enabled when `APP_ENV != production`. All routes are
under `/api/v1`; JSON is UTF-8; human sessions use cookies, agents use bearer
tokens. Errors are:

```json
{"error": {"code": "…", "message": "…", "request_id": "…"}}
```

## Human API (excerpt)

| Method / path | Purpose |
|---|---|
| `GET /auth/config` | public single-tenant / signup policy |
| `POST /auth/register` | public self-registration → account + session |
| `POST /auth/login`, `/auth/logout`, `/auth/reset` | session flows |
| `GET /me`, `/me/tenants`, `/me/sessions` | identity and devices |
| `GET /auth/invitations/{token}` | non-sensitive invite preview |
| `POST /auth/invitations/accept` | authenticated existing account joins another tenant |
| `GET /tenants/{t}/conversations` | chat list with unread and last message |
| `POST /tenants/{t}/conversations` | `{kind:"direct",peer_id}` or `{kind:"group",title,member_ids}` |
| `GET/PATCH /tenants/{t}/conversations/{id}` | detail, rename, owner transfer |
| `GET/POST /…/members`, `DELETE /…/members/{principal}` | membership |
| `GET /…/messages?before_seq=|after_seq=&limit=` | history |
| `POST /…/messages` | `{client_message_id, content, mentions, reply_to_message_id}`; content is text or card |
| `POST /…/messages/{m}/actions/{action_id}` | human invokes a card action (membership + message + agent grant + expiry checked) |
| `GET /…/messages/{m}/actions` | current actor's action states |
| `PUT /…/read-state` | monotonic `last_read_seq` |
| `PATCH /…/preferences` | `muted`, `archived` |
| `POST/DELETE /tenants/{t}/push/subscriptions`, `POST /push/test` | Web Push |
| `GET /tenants/{t}/admin/webhook-deliveries` | outbox view for agents |
| `GET/POST /tenants/{t}/admin/members` | member list, invite, role/status |
| `GET/POST/DELETE /tenants/{t}/admin/invitations` | list/create/revoke unused invitations |
| `GET/POST/DELETE /tenants/{t}/admin/contact-grants` | admin-approved contacts |
| `PATCH /tenants/{t}/admin/tenant` | `{policy: "admin_only"|"mutual_invite"}` |
| `POST /tenants/{t}/contact-invites` | one-time contact link (mutual policy) |
| `POST /tenants/{t}/contact-invites/redeem` | create a pending contact request |
| `GET /tenants/{t}/contact-requests` | own incoming/outgoing requests |
| `POST /tenants/{t}/contact-requests/{id}/accept|reject|cancel` | request transition, atomic grant |
| `GET/POST /platform/tenants` | legacy multi-tenant only; 403 when `SINGLE_TENANT=true` |

Message responses use `seq` as a decimal string to avoid JS precision loss.

## Agent API

`Authorization: Bearer <key_id>.<secret>`

| Method / path | Purpose |
|---|---|
| `GET /agent/me` | identity + scopes |
| `GET /agent/conversations` | only granted conversations; optional `context_ref` |
| `GET /agent/conversations/{id}/messages?after_seq=` | granted history |
| `POST /agent/conversations/{id}/messages` | `{idempotency_key, content, reply_to_message_id?}`; content is text or card; proactive sends omit `reply_to` |
| `POST /agent/conversations/{c}/messages/{m}/actions/{action_id}/status` | agent updates action status: pending/submitted/completed/failed/expired |
| `GET /agent/conversations/{id}/members` | minimal member list |
| `GET /agent/identity-links/{principal_id}` | verified external subject, or `unlinked` |

Agents cannot create conversations or invite members in P0.

## Webhook envelope (schema_version 1)

```json
{
  "schema_version": 1,
  "event": "message.received",
  "event_id": "…",
  "occurred_at": "2026-12-11T07:00:00Z",
  "tenant_id": "…",
  "agent_id": "…",
  "conversation": {"id": "…", "type": "group", "seq": "105"},
  "message": {"id": "…", "content": {"type": "text", "version": 1, "text": "…"}, "reply_to_message_id": null},
  "sender": {"principal_id": "…", "type": "human", "display_name": "Bride"},
  "mentions": ["…"],
  "identity_link": {"external_subject_id": "…", "status": "verified", "version": 1},
  "context_ref": {"id": "…", "version": 1},
  "delivery_mode": "mention_only"
}
```

Headers: `X-Messenger-Event-Id`, `X-Messenger-Timestamp`, `X-Messenger-Key-Id`,
`X-Messenger-Signature: sha256=<hex>`. Signature =
HMAC-SHA256(secret, `timestamp + "." + event_id + "."` || raw body). Receivers
must reject timestamps outside ±5 minutes and must dedupe by `event_id`.
`connectors/common/messenger.py` contains a reference verifier.

## WebSocket

`GET /api/v1/realtime?tenant_id=…` (upgrade to WSS in production). Cookie
session required; Origin must be allowed. Client messages: `{"type":"ping"}` and
`{"type":"resync"}`. Server events: `ready`, `message.created`,
`conversation.updated`, `member.changed`, `read.updated`, `access.revoked`,
`ping`/`pong`. Fan-out is filtered to conversations the session may read.
