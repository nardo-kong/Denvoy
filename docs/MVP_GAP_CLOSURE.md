# Denvoy — MVP gap closure status

Baseline: `7db7704` · This round: Gate A (Human Messaging MVP) on 2026-12-14.
Statuses are evidence-based; `NOT RUN` is never reported as PASS.
Environment: isolated `denvoy-test` PostgreSQL for pytest; public HTTPS staging
for Playwright. Synthetic data only.

**Gate A is not fully passed.** The fresh-user path works end to end, but rows
marked PARTIAL/NOT RUN below still block formal sign-off. Gate B/C are NOT STARTED.

## Gate A workstreams

| Ticket | Status | Evidence / remaining |
|---|---|---|
| MVP-01 invite registration via UI | PASS | Playwright: operator creates tenant, admin invites A/B/C, each redeems in a separate browser context; no seed/SQL |
| MVP-02 existing account joins another tenant | PASS | `test_existing_account_can_accept_second_tenant_invitation`; no password overwrite |
| MVP-03 Admin member UI | PASS | Members/invite/revoke/disable/reset via Admin → People; Playwright invitation flow; pytest contracts |
| MVP-04 Admin contacts UI | PASS | Playwright member pickers + grant; pytest ordinary-user/foreign-admin denial |
| MVP-05 self-service contact invites | PASS | Playwright A creates link, B redeems, A accepts, DM delivered; backend reject/cancel/expiry/policy-switch |
| MVP-06 contact refresh | PASS | `contact.changed` WS + refetch; Playwright sees contacts after grants |
| MVP-07 auth token safety | PARTIAL | row locks, 20-way concurrent redeem, single-use; log/referrer redaction reviewed, not scanned |
| MVP-08 account/session isolation | PARTIAL | cross-tab sign-out/account switch scripted and passing; logout network-failure path not changed/tested |
| MVP-09 Chats list | PARTIAL | search/unread/archive; 55-chat backend pagination + Load more exists; scroll/UI case not E2E |
| MVP-10 direct chat | PASS | Playwright A→B DM in both contexts without reload; canonical DM test |
| MVP-11 group details | PARTIAL | Playwright create/send/3 members; rename/add/remove/transfer/leave UI not E2E; 50-member limit not run |
| MVP-12 composer | PARTIAL | IME guard, mentions, quotes, 8k limit; UI mention/edit-residue not E2E |
| MVP-13 history | PARTIAL | 150-message backend pagination; scroll position/forced gap not E2E |
| MVP-14 read/unread | PARTIAL | monotonic read test; Playwright DM peer "Read"; background/two-device not run |
| MVP-15 preferences | PARTIAL | Playwright archive/hide/restore + mute/unmute; new-message unarchive/dual-device not run |
| MVP-16 responsive/i18n | PARTIAL | 360/390/768/1024/1440 screenshots; no language switch; no real-device keyboard |

## Bug tickets

| ID | Status | Fix / evidence |
|---|---|---|
| BUG-01 pre-join preview leak | FIXED | membership-epoch filter; `test_last_message_does_not_leak_pre_join_history` |
| BUG-02 optimistic/WS duplicate bubbles | FIXED | server-id/client-id merge + seq sort; Playwright no duplicate |
| BUG-03 seq gap | PARTIAL | gap detect/fill + polling code; no forced-gap test |
| BUG-04 unread NaN | FIXED | integer, explicit unread arithmetic; read tests |
| BUG-05 WS revocation window | PARTIAL | authoritative membership set per event; removed-member unit test; no missed-NOTIFY/WS kill test |
| BUG-06 send/member race locks | PARTIAL | conversation→membership lock order and re-read; no 100-way race |
| BUG-07 push/session binding | PARTIAL | subscription bound to session and revalidated; no revoke E2E |
| BUG-08 endpoint reassignment 500 | PARTIAL | atomic in-place transfer; no regression test |
| BUG-09 SSRF defaults | PARTIAL | private callbacks off in production, DNS re-check; no egress allowlist/scan |
| BUG-10 test DB safety | FIXED | guarded DSN + isolated `denvoy-test` tmpfs; A00 test and `make test` run |
| BUG-11 push per-device retry | PARTIAL | per-device outbox; no provider simulation |
| BUG-12 echo smoke false positive | PARTIAL | echo filters agent id; echo_demo still scans agent replies |
| BUG-13 idempotency fingerprint | FIXED | full content/mentions/reply fingerprint; test |
| BUG-14 notification tenant routing | PARTIAL | payload tenant + pending target; real multi-tenant device test not run |
| BUG-15 invite/reset race & cross-tenant reset | PARTIAL | 20-way redeem + shared-account reset 409; product policy pending |
| BUG-16 new conversation notify | FIXED | per-principal conversation event + resync; Playwright sees new DM |
| BUG-17 read semantics | PARTIAL | visible/at-bottom gating; DM peer receipt; two-device not run |
| BUG-18 offline copy | PARTIAL | banner no longer promises auto-retry; retry still manual |
| BUG-19 push permission gesture | PARTIAL | permission requested first; iOS device test pending |
| BUG-20 webhook identity/context revision | PARTIAL | revision checks implemented; no replay/rebind test |

## Single-workspace product change (issue #1)

| Item | Status | Evidence |
|---|---|---|
| One workspace per deployment | PASS | `SINGLE_TENANT=true`; `/me` one workspace; Profile switch hidden; Platform create tenant 403 |
| Public self-registration | PASS | `POST /auth/register`; Playwright register two users; 5 backend tests |
| Admin bootstrap | PASS | `INSTANCE_ADMIN_EMAIL` / first registrant; test |
| Invitation compatibility | PASS | existing invite tests plus 34-test regression |
| Internal tenant_id removal | NOT DONE | deliberately retained as singleton storage boundary; separate refactor |
| Email verification | NOT DONE | no SMTP; documented risk, rate limit + disable switch |
| SF Agent binding | NOT STARTED | separate future issue/feature |

## Gate B / C

Gate B (PWA push, load, fault injection, restore, CI, security scan) and Gate C
(Elli/SF connectors, OpenWA regression) are **NOT STARTED**. Real-device push,
the 100 WS / 20 msg/s target, restore drill and connector work are unverified.

## Next

1. Close Gate A PARTIAL rows: contact-invite UI E2E, 20-message IME, two-device
   read, ACK/gap fault injection, WS revocation, 100-way race, 50-member and
   >50-chat cases, language switch.
2. Gate B: real iPhone/Android push evidence, load, fault injection, restore, CI.
3. Gate C: Elli and SF adapters behind the Agent API in their own repositories.
