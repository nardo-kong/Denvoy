# P0 acceptance report — partial

Date: 2026-12-11 · Environment: Linux (2 vCPU, 7 GB RAM), Docker 29.1.3,
Compose 2.40.3, PostgreSQL 17-alpine, Python 3.12, Node 22, Chromium not yet
driven (no Playwright run).

Backend integration suite: **17 passed** against real PostgreSQL
(`docker compose exec api pytest -q` after installing dev requirements, or the
dev-container flow). Demo stack started with `docker compose up -d --build`;
`scripts/smoke.py` and `scripts/echo_demo.py` both pass through Nginx.

Legend: PASS = verified by automated test or reproducible command; PARTIAL =
implemented but not fully verified; NOT RUN = no evidence; N/A = out of P0 scope.

| Test | Status | Evidence / gap |
|---|---|---|
| T01 invite/login/logout/reset | PARTIAL | redeem, single-use, expiry, wrong credentials covered in `tests/test_api.py`; reset flow implemented and manually reachable, no automated test yet; log scanning for tokens not automated |
| T02 multi-device sessions | PARTIAL | revoke-one and revoke-all tested; WS disconnect on revocation relies on next heartbeat and is not automated |
| T03 cross-tenant access | PASS | `test_tenant_isolation` (HTTP 404 on foreign tenant) |
| T04 no-contact / non-member access | PASS | DM requires contact grant; messages/members return 404 for non-members (`test_group_history_boundary_and_member_removal`, `test_mentions_must_be_members_and_pagination`) |
| T05 DM + messaging + unread | PASS (API) | `test_dm_creation_is_canonical_and_idempotent`, `test_read_state_is_monotonic_and_unread`; UI not E2E tested |
| T06 group lifecycle | PARTIAL | group create/add/history/removal tested; rename and owner transfer implemented but untested; new member sees no prior history (tested) |
| T07 mention + quote | PARTIAL | structured mention validated against members; quote visibility enforced server-side; UI quote tested manually, no E2E |
| T08 duplicate/concurrent send | PASS | `test_concurrent_duplicate_send_produces_one_message` (16 parallel, one row); same-key different content → 409 |
| T09 membership removal race | NOT RUN | lock ordering implemented; no race test |
| T10 reconnect / resend | PARTIAL | client retries same `client_message_id`, WS reconnect + `after_seq`/poll reconciliation implemented; no network-fault harness |
| T11 crash recovery | NOT RUN | outbox lease reclaim implemented; no kill/restart test |
| T12 multi-process NOTIFY | PARTIAL | per-process LISTEN + fan-out and client polling exist; not exercised with >1 API replica |
| T13 read/mute/archive | PARTIAL | read cursors and unread tested; mute affects push worker (code path); archive API exists without UI |
| T14 Echo agent | PASS (manual) | `scripts/echo_demo.py` shows signed webhook → reply; `test_agent_registration_grant_and_signed_webhook` verifies HMAC and idempotent reply |
| T15 webhook/SSRF negatives | PARTIAL | invalid/revoked credential tested; timestamp/signature negatives and SSRF callback tests not automated |
| T16 Elli connector | NOT RUN | not implemented in this repo |
| T17 SF connector | NOT RUN | not implemented in this repo |
| T18 OpenWA regression | N/A | unchanged Elli/SF code was not touched |
| T19 iOS push | NOT RUN | requires a real device + Home Screen install |
| T20 Android/desktop push | NOT RUN | requires real devices |
| T21 push failure handling | PARTIAL | 404/410 expires subscription, 429/5xx retries; no automated provider simulation |
| T22 responsive QA screenshots | PARTIAL | Chromium 1400×900 and emulated 390×844 screenshots in `docs/qa/`; no real-device run, no 360/768/1024/1440 matrix |
| T23 load/performance | NOT RUN | no load harness executed |
| T24 migration/backup/licence | PARTIAL | Alembic from empty DB verified repeatedly; backup script exists, restore drill not executed; inventory written |
| T25 security scan | NOT RUN | no dependency/container scan executed |
| T26 mainland China network | NOT RUN | no regional testing |

## What this means

The backend core and the agent path are demonstrably working. The client builds
and is wired to real APIs, but has not been driven end-to-end in a browser in
this environment, and no real-device push, load, fault-injection or connector
work has been done. Treat this as an engineering prototype, not a pilot-ready
release.

## Next steps (in order)

1. Playwright E2E for login, DM, group, mention, reconnect and UI screenshots.
2. Real-device push test (iPhone Home Screen + Android Chrome) and capture
   evidence; fix iOS subscription flow if needed.
3. Fault injection for T09/T11/T12 (kill API after commit, expire leases, drop
   NOTIFY) and a two-replica run.
4. Load test to the 13.1 targets and record P50/P95/P99.
5. Enforce/verify CSP/CSRF/SSRF negatives; dependency and container scans.
6. Backup → restore drill with a real dump.
7. Elli and SF connectors in their own repositories, behind the Agent API.
8. Resolve the psycopg LGPL question (sign-off or driver swap).
