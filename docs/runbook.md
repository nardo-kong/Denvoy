# Runbook — Denvoy P0

Commands assume the repository root. `docker compose` project name is `denvoy`.

## First deploy

```bash
cp .env.example .env            # fill secrets; generate VAPID with gen_vapid
docker compose up -d --build    # migrations run before the API starts
docker compose ps               # api must be healthy
docker compose exec api python -m app.seed   # demo only
```

Production changes required first: `APP_ENV=production`, `COOKIE_SECURE=true`,
`PUBLIC_ORIGIN=https://…`, `TRUSTED_ORIGINS=https://…`, TLS terminator, real
`APP_SECRET_KEY` (≥32 chars) and VAPID keys. The API refuses to start with an
insecure production configuration.

## Remote access over Tailscale

Compose publishes the web container on `127.0.0.1:8080` only. On a host that is on
the tailnet (this deployment: `wmhotel`), expose it over HTTPS without touching the
public firewall:

```bash
sudo tailscale serve --bg --https=443 http://127.0.0.1:8080
tailscale serve status
# https://wmhotel.<tailnet>.ts.net -> http://127.0.0.1:8080
```

Then set `PUBLIC_ORIGIN` and `TRUSTED_ORIGINS` to the `https://…ts.net` origin and
`COOKIE_SECURE=true`, recreate the API container, and log in from any tailnet
device.

### Public demo via Funnel (explicit approval only)

```bash
sudo tailscale funnel --bg --https=443 http://127.0.0.1:8080
tailscale funnel status
# disable: sudo tailscale funnel --https=443 off
```

Funnel exposes the same HTTPS URL to the whole internet. Anyone with the URL can
log in with the seeded demo accounts — the seeded admin included. Only synthetic
data may be present; never enable Funnel against a tenant with real users.

## Health

```bash
curl -fsS http://localhost:8080/health/live
curl -fsS http://localhost:8080/health/ready     # includes alembic revision
docker compose logs --tail=100 api worker
curl -fsS http://localhost:9000/health           # echo connector
```

`/health/ready` fails with 503 when the DB or `alembic_version` is unavailable.
Worker logs a heartbeat every 30 s with outbox counts by state.

## Logs and correlation

Every API response carries `X-Request-ID`; audit rows and error bodies carry the
same id. Logs never contain message text, tokens or secrets.

## Database migration

```bash
docker compose exec api alembic current
docker compose exec api alembic upgrade head
```

Migrations are forward-only in P0. Take a backup before any destructive change
and record the revision in the change ticket.

## Backup

```bash
chmod +x deployment/backup.sh deployment/restore.sh
./deployment/backup.sh
# encrypted: BACKUP_GPG_RECIPIENT=ops@example.com ./deployment/backup.sh
```

Dumps land in `./backups` with 600 permissions, retained 14 days by default.
Restore (stops API and worker, recreates the DB, restores, restarts):

```bash
./deployment/restore.sh backups/denvoy-<stamp>.dump
```

After restore: `/health/ready`, login, open a conversation and send one message.
A backup → restore drill has **not** been executed in this environment yet (T24).

## Outbox

```sql
SELECT state, count(*) FROM outbox_events GROUP BY state;
SELECT id, kind, attempts, last_error_redacted FROM outbox_events
WHERE state IN ('pending','dead_letter') ORDER BY created_at DESC LIMIT 20;
```

Admin retry: `POST /api/v1/tenants/{t}/admin/webhook-deliveries/{id}/retry`
(only failed/dead-letter events for still-active agents). Expired leases are
requeued automatically every worker tick.

## Key rotation

- Session cookie: revoke all sessions (`POST /me/sessions/revoke-all`) — no key
  material to rotate.
- `APP_SECRET_KEY`: rotating invalidates stored agent webhook secrets. Plan:
  stop worker, rotate, reissue agent credentials, update connectors' secrets,
  restart worker.
- Agent API credential: issue a new credential, deploy it to the agent, then
  revoke the old key id. Both keys work during the overlap.
- VAPID: rotating invalidates existing browser subscriptions; users must
  re-enable notifications. Rotate only with a user communication plan.

## Common incidents

| Symptom | Check |
|---|---|
| 502 from Nginx | `docker compose ps`, api health, `docker compose logs api` |
| Messages stuck “sending” | WS status in UI; `/health/ready`; worker log; outbox `pending` |
| Webhook 401 at agent | key id / timestamp window / secret mismatch; `webhook-deliveries` admin view |
| Push not received | Profile notification state; subscription expired 404/410; iOS Home Screen requirement |
| Redis-free queue backlog | outbox counts; increase worker replicas (`docker compose up -d --scale worker=2`) |
| Suspected tenant leak | stop public traffic, preserve logs/DB snapshot, follow incident process; do not delete rows |

## Stop / start

```bash
docker compose stop api worker web
docker compose start api worker web
docker compose down            # keeps volumes
docker compose down -v         # DESTROYS data — never in production
```

## Isolated test environment

`make test` starts a disposable, passwordless PostgreSQL in the separate
`denvoy-test` Compose project (tmpfs, database `messenger_test`) and runs the
backend suite there. It never connects to the live Compose database; the test
guard rejects any DSN that is not `messenger_test` on `db-test`,
`dv-postgres`, `localhost` or `127.0.0.1`, and rejects `APP_ENV=production`.
`make test-down` removes it. `make e2e` runs Playwright in a one-off Node
container, producing `e2e/results/` and `docs/qa/gate-a-*.png`.

## Onboarding without SQL

1. Sign in as platform operator (`ops@example.com` in the demo seed). With no
   tenant membership the app shows **Platform → Create organisation**.
2. Create the tenant; copy the one-time admin invitation link.
3. The admin redeems the link, sets a display name and password, and lands in
   the tenant.
4. Admin → Contacts → Admin → People invites members; **Contacts** approves
   contacts. `admin_only` is the default tenant policy; `mutual_invite`
   enables self-service contact invitation links.
5. Members sign in, open **Contacts**, choose **Message**, or create a group.

No seeded accounts, SQL, curl or direct API calls are required for this path.
Do not use the public Funnel URL with real customer data.

## Single-workspace deployment

Each customer gets its own server, database and deployment. Set at minimum:

```dotenv
SINGLE_TENANT=true
INSTANCE_SLUG=main
INSTANCE_NAME="Customer Name"
INSTANCE_ADMIN_EMAIL=owner@customer.example
ALLOW_PUBLIC_SIGNUP=true
```

The API creates the workspace on startup if it does not exist. The owner
registers with `INSTANCE_ADMIN_EMAIL` and becomes admin; later registrations are
members. There is no tenant switch or Platform console. Do not run `app.seed`
on a customer deployment. The internal `tenants` row is the one workspace and
must not be exposed as a multi-tenant feature.

If `INSTANCE_ADMIN_EMAIL` is empty, the first registrant becomes admin: register
the owner immediately after deployment, before sharing the URL.

New single-workspace instances start with `contact_policy=mutual_invite`, so a
member can copy the sign-up link, ask another person to register, then issue a
one-time contact invitation. An admin can switch the workspace back to
`admin_only` in Admin → Contacts.
