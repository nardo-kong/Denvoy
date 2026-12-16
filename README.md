# Denvoy — Agent Messenger (P0 prototype)

Denvoy is a self-hosted, single-workspace messaging PWA for people and named AI agents. One deployment
serves one customer; multiple customers use separate deployments. It does not read or write Elli / SF
business databases, and it does not depend on paid chat, push or identity SaaS.

This repository contains a runnable P0 slice: web client, API, realtime gateway, durable outbox, Agent
Integration API, signed webhooks, a reference Echo Agent and Docker Compose deployment.

> Status: **P0 in progress.** See [docs/ACCEPTANCE_REPORT.md](docs/ACCEPTANCE_REPORT.md) for an honest,
> test-by-test status. Nothing here is approved for real customer data.

## What works today

- Self-registration with email and password, plus invitation links for admin-driven onboarding.
  Argon2id passwords, server sessions, CSRF and Origin checks, device session revocation and
  admin-issued password-reset links.
- One workspace per deployment (`SINGLE_TENANT=true`); new workspaces start with `mutual_invite`
  contact links (an admin can switch to `admin_only`).
- Direct and group conversations, membership epochs (history visible only from join), owner transfer,
  mute/archive preferences, structured mentions, quotes, read cursors, unread counts.
- Interactive cards: Agent-sent `CardContent` with markdown, facts, sources, dividers, status and
  action buttons; a safe declarative React renderer, signed `message.action_invoked` webhooks,
  action state sync across devices, expiry and duplicate protection. See `docs/INTERACTIVE_MESSAGES.md`.
- Message send with per-conversation `seq`, idempotency by `client_message_id`, optimistic UI with
  retry, history pagination, WebSocket live updates with reconnect and periodic reconciliation.
- Durable PostgreSQL outbox with retries/backoff, dead-letter handling and admin replay.
- Agent registry, scoped bearer credentials, conversation grants (`observe_all` / `mention_only`),
  verified identity links, opaque context links, HMAC-signed webhooks and an agent send API.
- Web Push (VAPID + RFC 8291 `aes128gcm`) implemented directly on `cryptography` — no extra push SDK.
  Includes service worker, installable manifest and iOS Home Screen guidance.
- Docker Compose: PostgreSQL, API, worker, Echo connector and Nginx serving the SPA.

## Quick start

Requirements: Docker Engine + Compose v2. Node/Python are not needed on the host.

```bash
git clone https://github.com/nardo-kong/Denvoy.git
cd Denvoy

cp .env.example .env
# fill POSTGRES_PASSWORD, APP_SECRET_KEY (openssl rand -base64 48)
# generate VAPID keys:
docker compose run --rm api python -m app.tools.gen_vapid
# paste VAPID_PUBLIC_KEY / VAPID_PRIVATE_KEY into .env

docker compose up -d --build
docker compose exec api python -m app.seed     # demo data only, never in production
```

Open <http://localhost:8080>. Demo accounts (password = the `SEED_PASSWORD` you set in `.env`):

| Account | Role |
|---|---|
| `admin@wmhotel.test` | Hotel tenant admin |
| `bride@example.test` | Hotel member, owner of “Our Wedding” group |
| `coordinator@example.test` | Hotel member |
| `employee1@acme.test` | Enterprise member, DM with SF Agent |

Seed prints one-time agent tokens (`ak_seed_elli…`, `ak_seed_echo…`, `ak_seed_sf…`) and the webhook
signing secret. These are development values; `.env` is git-ignored.

Smoke checks:

```bash
docker compose exec api python -m scripts.smoke http://web
docker compose exec api python -m scripts.echo_demo http://web   # @Echo Agent in the demo group
```

API docs (non-production): <http://localhost:8080/api/docs>.

### Onboarding a real new user

1. Open the deployment URL and choose **Create an account**. Enter a display name, email and
   password (12+ characters). The account joins the one workspace immediately.
2. If `INSTANCE_ADMIN_EMAIL` matches this email, the account is the workspace admin; otherwise it is
   a member. The owner should register the admin email first.
3. In **Contacts → Add a contact**, copy the sign-up link for someone new. After they register, create
   a one-time contact invitation and send it; they redeem it while signed in, then you accept. An
   admin can instead grant contacts in Admin → Contacts, or switch the workspace to `admin_only`.
4. Users sign in, open **Contacts**, choose **Message**, or create a group.

No SQL, curl, API calls, tenant switching or Platform console are needed. The internal `tenant_id`
column is a storage boundary for the single workspace, not a user-facing feature.

## Tests

Integration tests run against real PostgreSQL, never SQLite:

```bash
make test        # isolated tmpfs PostgreSQL (project denvoy-test), 34 tests
make e2e         # Playwright; single-tenant is the default (E2E_SINGLE_TENANT=false for legacy multi-tenant)
```

`make test` starts a disposable, passwordless PostgreSQL in the separate
`denvoy-test` Compose project and runs pytest there. The suite refuses to run
against any database not named `messenger_test`. `make e2e` runs Playwright in a
one-off Node container and stores traces/video under `e2e/results/`.

Without `make`, run the same thing directly (bash/zsh, from the repo root):

```bash
docker compose -p denvoy-test -f docker-compose.test.yml up -d --wait
docker run --rm --network denvoy-test_default -v "$PWD":/repo -w /repo/backend \
  -e TEST_DATABASE_URL="postgresql+psycopg://denvoy_test@db-test:5432/messenger_test" \
  python:3.12-slim sh -c "python -m venv /tmp/v && /tmp/v/bin/pip install -q -r requirements.txt -r requirements-dev.txt && /tmp/v/bin/pytest -q"
docker compose -p denvoy-test -f docker-compose.test.yml down -v
```

Current suite: 34 tests covering auth,
CSRF, tenant isolation, invitation binding, canonical DMs, idempotent and concurrent sends, group
history boundaries, member removal, read cursors, pagination, mention validation, agent credentials,
signed webhook delivery, credential revocation and WebSocket handshake.

## Architecture

```
Browser / PWA ──HTTPS/WSS──► Nginx ──► FastAPI (REST + WS)
                                        │
                                        ├── PostgreSQL (source of truth, LISTEN/NOTIFY wake-up)
                                        └── outbox_events ──► Worker ──► signed webhooks ──► Agents
                                                                   └──► Web Push (self-hosted VAPID)

Connectors (Elli / SF / Echo) ──scoped REST + signed webhook──► Agent Gateway
```

Rules kept deliberately:

- Postgres is authoritative; NOTIFY carries IDs only and is never the queue.
- Messages are committed together with outbox rows; ACK means “persisted”.
- One workspace per deployment; `tenant_id` remains an internal scoped boundary and is re-checked in the service layer. Multiple customers use separate deployments.
- Agents use their own credentials and grants; they never use human sessions or the database.

## Repository layout

```
backend/            FastAPI app, models, services, routers, worker, Alembic migrations, tests
frontend/           React + TypeScript + Vite PWA (custom CSS, no UI framework dependency)
connectors/common/  small Python client + webhook signature verifier
connectors/echo/    reference agent (signature check, dedupe, reply, proactive send endpoint)
deployment/         Nginx config, container entrypoint, backup/restore scripts
docs/               ADRs, threat model, runbook, acceptance report, license inventory
docker-compose.yml
.env.example
```

## Security posture (P0)

- HTTPS/WSS is expected in front of the stack (host Nginx or a TLS terminator). The bundled Nginx is
  HTTP-only for local use; `APP_ENV=production` refuses insecure cookies/origins and missing VAPID keys.
- Passwords: Argon2id (`m=64MiB, t=3, p=4`). Session cookies are HttpOnly + SameSite=Lax; CSRF is a
  double-submit token checked on every unsafe cookie-authenticated request.
- Webhook callbacks and push endpoints are SSRF-checked (HTTPS, no userinfo, private ranges blocked
  unless explicitly allowed for development).
- Logs never include message bodies, tokens or secrets. Audit rows carry metadata only.

See [docs/security.md](docs/security.md) for the threat model and remaining gaps.

## Known limitations (P0)

- Attachments/images, rich cards and action buttons are P1 and not implemented.
- Archive/mute controls exist; group details cover rename/add/remove/owner transfer/leave.
- Self-service contact invitations are opt-in per workspace (`mutual_invite` policy).
- Real-device push (iOS 16.4+ Home Screen, Android Chrome) has not been exercised in this environment.
- The full Traditional Chinese/English switcher is not implemented yet.
- Load targets (100 WS connections, 20 msg/s, 100k messages) are not yet measured.
- Elli and SF connectors are not implemented; only the Echo reference connector ships.
- psycopg is LGPL-3.0-only; using it as a library is recorded in `LICENSE_INVENTORY.md` and needs the
  product owner's sign-off (or a swap to a permissive driver).
- Playwright E2E covers Gate A onboarding, contacts, DM and group chat; interactive cards are covered by backend tests and live staging screenshots. Gate B/C (real-device push, load, connectors) are not run.

## License

Proprietary, all rights reserved (see `LICENSE`). Third-party notices live in `LICENSE_INVENTORY.md`.
