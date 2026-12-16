# Acceptance report — Gate A (Human Messaging MVP)

Date: 2026-12-14 · Release: `v0.1.2-gate-a` (annotated tag; see `git show`)
Environment: Linux 2 vCPU / 7 GB, Docker 29.1.3, Compose 2.40.3, PostgreSQL 17,
Python 3.12, Node 22. Public test URL: `https://wmhotel.tail05ae80.ts.net`
(Tailscale Funnel, synthetic data only).

## 2026-12-16 — Interactive Message Framework v1

Denvoy now persists, renders and acts on Agent-sent cards without executing
HTML/JavaScript. Shared contracts are frozen in `contracts/interactive_message.v1.json`
and `contracts/action_event.v1.json` (byte-identical in Agent Platform
`contracts/jsonschema/`).

| Item | Status | Evidence |
|---|---|---|
| Text + Card content schema | PASS | Pydantic discriminated union; invalid duplicate action ids / javascript URLs return 422; 39 Denvoy tests pass |
| Text/Markdown/FactSet/Source/Divider/ActionButton/Status | PASS | Card renderer `frontend/src/card.tsx`; live knowledge card screenshot |
| Persistence, Agent API, history, WS, Push preview/fallback | PASS | `test_interactive_cards.py`; preview field in push outbox; live card stored and reloaded |
| Safe CardRenderer | PASS | Declarative React text nodes, http(s) links only, no HTML/JS execution |
| Action invocation API + signed webhook | PASS | `POST /actions/{id}`, outbox `message.action_invoked`; live action event completed |
| Auth: user, membership, agent grant, message, expiry | PASS | backend tests: outsider/actor mismatch, expired, duplicate, already-used sibling action |
| Status lifecycle + cross-device sync | PASS | submitted → completed; WS `message.action_updated`; reload/mobile shows completed |
| Denvoy live acceptance | PASS | knowledge card → Resolved: AP case RESOLVED, `ticket_operations=0`; Confirm card → Edit details → Cancel: ABANDONED, no ticket |
| Agent Platform cards/actions | PASS | AP 97 passed, 1 skipped (fixture): knowledge/source/feedback card, FactSet confirm/edit/cancel, token binding, workflow transitions |
| Non-HelpDesk generic card | PASS | `test_generic_non_helpdesk_agent_card_reuses_framework` (Expense approval Approve/Reject); AP `test_generic_cards.py` |
| Live Confirm ticket creation | NOT RUN (live Zammad) | verified in isolated fixture tests; intentionally no live Zammad ticket created |
| Responsive screenshot QA | PASS (Playwright + browser) | `e2e/tests/interactive-card.spec.ts` 1 passed (10.7s, image v1.66.0); screenshots `docs/qa/playwright-card-*.png`, `interactive-confirm-*.png`; mobile overflow 0 |

Live staging URL: `https://d-hrt.tail05ae80.ts.net/` (synthetic demo only).
Remaining non-scope: Gate A reliability rows and Gate B/C from the earlier report;
interactive framework does not mark the whole P0 complete.
Agent Platform evidence and live checks are recorded in `/opt/agent-platform/docs/INTERACTIVE_MESSAGES.md`.

## 2026-12-14 architecture change — single workspace + self-registration (issue #1)

Product direction changed: one deployment = one customer workspace, and users
register themselves. Implemented and verified in this working tree:

| Item | Result |
|---|---|
| Public registration | `POST /auth/register`; duplicate email 409, 12-char minimum, rate limited |
| One workspace | `SINGLE_TENANT=true`; `/me` returns one workspace; agent text and tenant switch hidden |
| Admin bootstrap | `INSTANCE_ADMIN_EMAIL` becomes admin; later registrations are members |
| Invitation compatibility | existing invitation links still work alongside self-registration |
| Platform console | `POST /platform/tenants` returns 403 when single-tenant |
| Backend evidence | **34 passed** (6 new single-tenant tests; previous 28 regression tests retained) |
| UI evidence | single-tenant Playwright: register two users → admin grants → DM, **1 passed in 14.4 s**; legacy multi-tenant tests are skipped in this mode |
| Screenshot | `docs/qa/single-tenant-mobile.png` |

Residual, documented: the internal `tenant_id`/`tenants` row remains as the
singleton storage boundary. There is no email verification (no SMTP); public
registration is rate-limited and can be disabled with
`ALLOW_PUBLIC_SIGNUP=false`. This is not a formal identity-verification policy.
The SF Agent binding flow is a separate future feature and is **not implemented**
here.

**Verdict: Gate A is NOT fully passed.** New-user onboarding, contacts, DM,
group chat and the core reliability fixes are demonstrated through the UI, but
several Gate A rows remain PARTIAL or NOT RUN. Gate B and Gate C are NOT STARTED.
Nothing here is approved for real customer data or as a WhatsApp replacement.

## Executed evidence

| What | Command | Result |
|---|---|---|
| Backend integration, isolated DB | `make test` (project `denvoy-test`, tmpfs, `messenger_test`) | **34 passed** in 25.23 s |
| Backend, existing dev DB | `docker exec … .venv/bin/pytest -q` | 34 passed |
| Playwright, single-tenant public HTTPS | `make e2e` (single mode) | **1 passed** in 14.4 s; legacy multi-tenant tests skipped |
| Screenshots | `docs/qa/gate-a-{360,390,768,1024,1440,desktop,mobile}.png` | captured from the passing run |
| Migration | `alembic current` in container | `393f2031bbfe (head)` |
| Health | `curl --resolve … /health/ready` | `{"status":"ready","migration":"393f2031bbfe"}` |

The Playwright test uses the real UI for every onboarding step: operator creates
a fresh tenant, admin invites A/B/C, each opens a separate invitation link in a
separate browser context, sets name/password, admin grants contacts, A and B
exchange DMs, A creates a group with B/C, and the second tab signs out and
switches accounts. No seed account, SQL, curl or API shortcut is used for the
onboarding path. A22's cross-tab switch is now scripted inside that run.

## Gate A matrix

Legend: PASS = executed evidence for the stated scope; PARTIAL = implemented and
partly executed; NOT RUN = no evidence. A "PASS" below does not cover rows whose
scope is listed as PARTIAL.

| ID | Status | Evidence / remaining gap |
|---|---|---|
| A00 | PASS | `test_a00_guard_rejects_live_databases`; isolated `denvoy-test` run; test guard rejects non-`messenger_test` DSNs |
| A01 | PASS | Playwright: operator → fresh tenant → 3 invitations → 3 new contexts → names/passwords → Chats; screenshots |
| A02 | PASS | 20 concurrent redeems: one success only, others rejected (400/409/429 rate limit); single-use token test; no token in logs verified by code review only |
| A03 | PASS | `test_existing_account_can_accept_second_tenant_invitation`; no password overwrite; disabled-member policy test |
| A04 | PARTIAL | reset token single-use/expiry and old-session revocation tested; no automated cross-device logout-failure test; cross-tenant admin reset is blocked with 409 pending product policy |
| A05 | PASS | Playwright Admin → Contacts grant UI; pytest negative ordinary-user/foreign-admin paths; no UUID typed |
| A06 | PASS | Playwright mutual-invite flow: A creates link, B redeems, A accepts, DM delivered; backend reject/cancel/expiry/policy-switch tests |
| A07 | PASS | Playwright A→B DM in both contexts without reload; `test_dm_creation_is_canonical_and_idempotent` |
| A08 | PARTIAL | Playwright sends/receives basic messages; backend tests cover blank/overlong/mention/idempotency; 20-message bilingual/IME case not automated |
| A09 | PARTIAL | `test_read_state_is_monotonic_and_unread`; Playwright DM peer "Read" flag; background/two-device/read-old-message cases not run |
| A10 | PARTIAL | 20 concurrent same-ID sends produce one row; full-payload fingerprint test; delayed-ACK/WS-first and 100-client UI case not run |
| A11 | NOT RUN | client retry/reconnect code exists; no ACK-drop or network-switch harness |
| A12 | NOT RUN | contiguous-cursor/gap-fill code exists; no forced-gap test |
| A13 | PARTIAL | `_allowed_principals` excludes a removed member; no live WS fan-out test with missed NOTIFY or non-responding client |
| A14 | PARTIAL | conversation→membership lock ordering; no 100-way send/add/remove race |
| A15 | PASS | `test_last_message_does_not_leak_pre_join_history`; rejoin epoch behavior covered |
| A16 | PARTIAL | Playwright group create/send/3 members; rename/add/remove/transfer/leave UI exists but is not E2E-tested; 50-member limit not exercised |
| A17 | PARTIAL | structure/mention membership and quote visibility tests; UI mention picker/manual-@/edit-residue not E2E |
| A18 | PARTIAL | 150-message and 55-chat backend pagination tests (no duplicates); Chats has Load more; scroll-position/read-old-message E2E not run |
| A19 | PARTIAL | Playwright archives/hides/restores and mutes/unmutes the group; new-message unarchive and dual-device persistence not run |
| A20 | PARTIAL | 360/390/768/1024/1440 screenshots from the passing run; no language switch yet; no real iPhone/Android keyboard/safe-area run |
| A21 | PARTIAL | cross-tenant/negative contact and message tests; no full XSS/CSRF/Origin scan |
| A22 | PARTIAL | cross-tab sign-out/account switch scripted and passing; pending old requests and tenant-switch mid-send not separately tested |

## Original PRD T01–T26

| ID | Status | Basis |
|---|---|---|
| T01 | PARTIAL | A01/A02/A03 pass; A04 reset/trust-boundary gaps |
| T02 | PARTIAL | session revocation tests; WS/push kill not run |
| T03 | PASS | cross-tenant HTTP 404 test |
| T04 | PASS | contact/member/default-deny tests |
| T05 | PASS | UI DM E2E plus API unread test |
| T06 | PARTIAL | group E2E basic; lifecycle edge cases |
| T07 | PARTIAL | mention/quote backend; UI E2E not complete |
| T08 | PARTIAL | 20-way same-ID test; not the original 100-client target |
| T09 | NOT RUN | race/kill harness absent |
| T10 | PARTIAL | retry/gap code; no network-fault run |
| T11 | NOT RUN | outbox lease recovery not exercised |
| T12 | PARTIAL | single-replica LISTEN/NOTIFY; multi-replica not run |
| T13 | PARTIAL | read/unread backend; A09/A18/A19 gaps |
| T14 | PASS (manual) | Echo webhook/reply smoke; no new proactive-send E2E |
| T15 | PARTIAL | HMAC/replay tests partial; SSRF scan absent |
| T16 | NOT RUN | no Elli connector in this repo |
| T17 | NOT RUN | no SF connector in this repo |
| T18 | NOT RUN | OpenWA regression not executed (baseline was N/A) |
| T19 | NOT RUN | no real iPhone push |
| T20 | NOT RUN | no Android/desktop real-device push |
| T21 | PARTIAL | push error classification code; no provider simulation |
| T22 | PARTIAL | five viewport screenshots; language switch and real-device keyboard missing |
| T23 | NOT RUN | no load test |
| T24 | PARTIAL | migrations verified; backup→restore drill not run; psycopg LGPL unsigned |
| T25 | NOT RUN | no dependency/container scan |
| T26 | NOT RUN | no mainland network test |

## Gate B / Gate C

Both are **NOT STARTED** in this round: no real-device notifications, no load
or fault-injection run, no backup restore, no CI/security scan, no Elli/SF
connector and no OpenWA regression. B12/T26 are BLOCKED by hardware/network
availability, not passed.

## Remaining Gate A work before sign-off

1. A08 20-message/IME; A09 two-device/background read.
2. A11/A12 fault injection (ACK drop, forced seq gap, reorder) and A13/A14 WS
   revocation and 100-way race.
3. A16 full group lifecycle and 50-member limit; A18 >50 chats and scroll.
4. A19 dual-device mute/archive; A20 language switch and real-device keyboard.
5. A04/A21 reset trust-boundary decision and XSS/CSRF/Origin scan.

## Reproduction

```bash
cd /home/nardo/Projects/Denvoy
make test                 # 34 passed, isolated tmpfs PostgreSQL
make e2e                  # Playwright, requires E2E_SEED_PASSWORD and HTTPS URL
docker compose exec -T api alembic current
curl -s https://<test-host>/health/ready
```

Test traces/videos are under `e2e/results/`; screenshots under `docs/qa/`.
