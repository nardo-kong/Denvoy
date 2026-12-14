# Test plan and commands

## Safety

Tests refuse to run without an explicit `TEST_DATABASE_URL`. The guard rejects
any database not named `messenger_test`, any host not in
`db-test / dv-postgres / localhost / 127.0.0.1`, and `APP_ENV=production`.
`make test` starts a disposable, passwordless PostgreSQL (tmpfs, separate
project `denvoy-test`) and never touches the live Compose database.

## Layers

| Layer | Command | Current |
|---|---|---|
| Backend integration (real PostgreSQL) | `make test` | 34 tests, 25.23 s |
| Playwright single-tenant E2E | `make e2e` with `E2E_SINGLE_TENANT=true` | 1 passed, 14.4 s; self-registration + admin grant + DM |
| API smoke | `make smoke` (after `make seed`) | demo data only |
| Load | not implemented | NOT RUN |
| Fault injection | not implemented | NOT RUN |
| Backup/restore drill | `deployment/backup.sh` + `restore.sh` | NOT RUN |
| Security scan | pending CI | NOT RUN |

## Gate A coverage

| ID | Test |
|---|---|
| A00 | `test_a00_guard_rejects_live_databases`; isolated `denvoy-test` run; 34 total |
| A01 | Playwright `gate-a.spec.ts` (operator → tenant → admin invite → users) |
| A02 | 20 concurrent redeems; one success (rate-limited/duplicate attempts rejected) |
| A03 | `test_existing_account_can_accept_second_tenant_invitation` |
| A04 | session revocation pytest + manual reset flow (partial) |
| A05 | admin members/grants pytest + Playwright grant UI |
| A06 | Playwright mutual contact invite/redeem/accept/DM; backend reject/cancel/expiry/policy switch |
| A07 | Playwright direct chat |
| A08 | pytest message/mention tests; Playwright composer |
| A09 | `test_read_state_is_monotonic_and_unread` (UI read evidence partial) |
| A10 | `test_concurrent_duplicate_send_produces_one_message`, `test_idempotency_fingerprint_includes_mentions` |
| A11 | client retry/gap code; fault injection NOT RUN |
| A12 | gap fill code; forced-gap test NOT RUN |
| A13 | per-message membership fan-out; kill test NOT RUN |
| A14 | lock ordering implemented; 100-way race NOT RUN |
| A15 | `test_last_message_does_not_leak_pre_join_history` |
| A16 | Playwright group create/send; rename/transfer not E2E |
| A17 | mention/quote pytest; UI picker manual |
| A18 | 150-message and 55-chat backend pagination; Load more UI present; scroll test NOT RUN |
| A19 | Playwright archive/hide/restore + mute/unmute; dual-device NOT RUN |
| A20 | five viewport screenshots captured; language switch and real devices NOT RUN |
| A21 | cross-tenant pytest; XSS/CSRF negative partial |
| A22 | scripted in `gate-a.spec.ts`: second tab signs out, first tab must leave the account, then login B |

## Evidence locations

- pytest: console output; CI artifacts to be added.
- Playwright: `e2e/results/` (junit, traces, video) and `docs/qa/gate-a-*.png`.
- Screenshots must be copied immediately after capture (the capture path is reused).
