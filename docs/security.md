# Security notes and threat model (P0)

This is a prototype security baseline, not a certification. P0 data is synthetic.

## Assets

- Message content and membership metadata (confidential, tenant-scoped).
- Password hashes, session tokens, agent API secrets, webhook signing secrets.
- Identity links between Messenger principals and business subjects (SF user id,
  Elli person id) — high impact if crossed.

## Trust boundaries

| Boundary | Control |
|---|---|
| Browser ↔ API | HTTPS in production, SameSite=Lax HttpOnly session cookie, CSRF double-submit, Origin allowlist, CSP at Nginx, `Cache-Control: no-store` on APIs |
| Tenant ↔ tenant | `tenant_id` on every scoped row, service-layer checks, 404 for unknown resources, composite lookups; negative tests in `tests/test_api.py` |
| Conversation ↔ conversation | active membership required at HTTP, WS fan-out, history reads and push worker re-checks; membership epochs bound history |
| Agent ↔ platform | scoped bearer credential, per-conversation grant, signature-verified webhooks, SSRF-checked callbacks; agents cannot read tenant directories |
| Platform ↔ push provider | VAPID JWT per endpoint origin; subscription endpoint SSRF check; payload contains no message text |
| Platform ↔ agent callback | HMAC-SHA256 over timestamp + event id + raw body, ±5 min timestamp window, key id rotation window, no redirects followed |

## Implemented controls

- No real credentials are committed. `.env` is ignored; `.env.example` contains
  empty placeholders; demo passwords come from the local `.env` only; test
  credentials are generated per run.

- Argon2id password hashing (m=64 MiB, t=3, p=4); identical error and timing path
  for unknown accounts; login/redeem/reset rate limits per IP.
- One-time invitation and reset tokens: 32 random bytes, stored as SHA-256,
  purpose- and email-bound, expiry, `used_at` enforcement.
- Session revocation on logout, password reset, admin disable and “revoke all”;
  WS revalidation on every heartbeat.
- Agent credential revocation is immediate; token lookup is by globally unique
  key id; secrets are shown once.
- Webhook dispatch re-checks agent status, grant and membership before sending;
  revoked targets are cancelled, not retried.
- Query parameters use SQLAlchemy expressions; no string interpolation of user
  input into SQL (the only `text()` fragments are static statements).
- XSS: React escapes text; message text is rendered as text, never HTML.
- Sensitive headers and bodies are never logged; `last_error_redacted` stores a
  short code only.

## Known gaps / P1

- No MFA/SSO; no self-service account recovery (admin-issued links only).
- No attachment scanning, no E2EE (agents need server-side content by design).
- Rate limits are in-process; a multi-replica deployment needs a shared limiter.
- Push delivery on iOS requires Home Screen installation; real-device push has
  not been verified here.
- Audit coverage is partial (auth, invitations, admin changes, conversation
  changes); message sends are not audited by design, but admin reads are absent.
- The bundled Nginx terminates HTTP; production must add TLS and HSTS.
- `psycopg` is LGPL-3.0-only — recorded for legal review.
- No automated dependency or container scanning yet (T25 not run).

## Public self-registration (single-workspace mode)

`POST /auth/register` is enabled by `ALLOW_PUBLIC_SIGNUP=true` and is only
available when `SINGLE_TENANT=true`. It creates a normal member in the one
workspace; `INSTANCE_ADMIN_EMAIL` (or the first registrant when unset) is the
admin bootstrap. Controls: 10 requests/minute per IP, 12-character minimum,
Argon2id hashing, CSRF/Origin guard, duplicate-email 409 and no automatic
password reset. There is **no email verification** because the deployment has
no SMTP dependency; an attacker can register an address they do not own. Rate
limits, admin/contact approval and a future verification step are the
mitigations. Set `ALLOW_PUBLIC_SIGNUP=false` where self-registration is not
appropriate.
