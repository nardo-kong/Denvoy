# ADR-002 — Identity, sessions and agent credentials

Status: accepted (P0) · Date: 2026-12-11

## Context

The spec requires four non-interchangeable concepts: global user (login),
tenant membership (data boundary), conversation membership (chat access) and
external business identity (agent-side mapping). Agents must never use a human
session, and a bearer token must identify exactly one agent.

## Decision

- `users` is the login identity; `tenant_members` and `principals` are created
  per tenant. A human principal is unique per `(tenant, user)`.
- Human authentication uses server sessions. The cookie stores an opaque token;
  only its SHA-256 hash is stored (`sessions.token_hash`). Idle 7 days, absolute
  30 days, both configurable. Revocation closes WebSockets on their next
  heartbeat because each ping revalidates the session and membership.
- Unsafe cookie-authenticated requests require a double-submit CSRF header; the
  Origin header is checked when present.
- Agents authenticate with `Authorization: Bearer <key_id>.<secret>`. `key_id`
  is **globally unique** (this was a bug found during Echo integration: per-agent
  uniqueness allowed two agents to share a key id and one to impersonate the
  other). Only the secret hash is stored.
- Agent webhook signing secrets are encrypted at rest with a key derived from
  `APP_SECRET_KEY`; they are returned exactly once at credential creation.
- Agent conversation access requires three things at once: an active
  `agent_conversation_grants` row, an active `conversation_memberships` row for
  the agent principal, and an active agent. Revoking any one cancels queued
  deliveries before they are sent.

## Consequences

- Rotating `APP_SECRET_KEY` invalidates stored webhook secrets; the rotation
  runbook must reissue agent credentials.
- Password hashes use Argon2id with recorded parameters; no plaintext password
  is ever stored, logged or returned. Admin “reset” creates a one-time link, not
  a password.
