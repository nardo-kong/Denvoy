# ADR-001 — Stack and deployment topology

Status: accepted (P0) · Date: 2026-12-11

## Decision

React + TypeScript + Vite for the PWA, FastAPI + SQLAlchemy + Alembic on
PostgreSQL, native WebSocket for realtime, a PostgreSQL-backed outbox with a
dedicated worker, self-hosted Web Push (VAPID + RFC 8291), and Docker Compose
behind Nginx OSS.

## Rationale

- The team already operates FastAPI/PostgreSQL services; operations stay simple.
- PostgreSQL provides transactions, `FOR UPDATE` sequencing, partial unique
  indexes and `LISTEN/NOTIFY` without adding Redis.
- No chat/push/SSO SDK: licences stay permissive and the product has no vendor
  lock-in. Web Push was implemented on `cryptography` rather than MPL libraries.
- A single deployable API process (plus worker) is enough for the P0 target of
  100 concurrent sockets; the design still allows more API replicas because
  NOTIFY reaches every process and each process fans out to its own sockets.

## Consequences

- We own the messaging core, retries and push encryption; bugs are ours.
- Horizontal scaling of the API is possible, but outbox claims are single-writer
  per row via `FOR UPDATE SKIP LOCKED`; more workers are safe.
- No attachments in P0; adding object storage later must not put chat bodies in
  the service worker cache.

## Rejected alternatives

- Redis/arq/Celery: another paid-free component to operate; Postgres outbox is
  sufficient at this scale.
- Socket.IO or a hosted realtime service: extra licence/protocol surface.
- SQLite: cannot exercise the concurrency and locking semantics the spec
  requires; tests must use real PostgreSQL.
