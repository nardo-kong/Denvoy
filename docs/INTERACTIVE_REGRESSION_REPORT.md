# Interactive Messages — Regression Report (2026-12-16)

Environment: isolated test DB `messenger_test` on `dv-postgres`; live staging
`https://d-hrt.tail05ae80.ts.net` (synthetic sf-helpdesk workspace only).

## Automated tests

| Suite | Command | Result |
|---|---|---|
| Denvoy backend full | `pytest -q` in `backend/` with `TEST_DATABASE_URL=…/messenger_test` | **39 passed, 2 warnings in 38.35s** |
| Interactive cards only | `pytest -q tests/test_interactive_cards.py` | **5 passed** |
| Denvoy frontend | `npm run build` | built successfully (Vite, TypeScript) |
| Denvoy Playwright card screenshot QA | `npx playwright test tests/interactive-card.spec.ts` (v1.66.0 image) | **1 passed (10.7s)**; desktop 1440×900 + mobile 390×844, overflow 0 |
| Agent Platform full | fixture env, `pytest /workspace/tests -q` on `agent_platform_test` | **97 passed, 1 skipped, 5 warnings in 7.00s** |
| Agent Platform interactive | `tests/helpdesk/test_interactive.py` | **6 passed** |
| Agent Platform generic card | `tests/test_generic_cards.py` | **1 passed** |

Interactive card test coverage in Denvoy: card persistence/history, malformed
card rejection (bad link, duplicate action ids), action authz (outsider,
wrong-tenant, human-sent card), duplicate client_action_id, sibling action 409,
expiry, signed `message.action_invoked` payload, agent status updates, push
preview/fallback, generic non-HelpDesk Expense approval card.

## Live staging checks

1. Guest asked `How do I request leave?` → Denvoy message seq 202 rendered
   `Knowledge base answer` card with markdown, cited sources, `Resolved` /
   `Not resolved`.
2. Clicked `Resolved` in the Denvoy UI → AP case `55c9b3aa-0953-44fc-b228-3606d0bb6bdc`
   state `RESOLVED`, action event `resolved` `completed`, `ticket_operations=0`.
3. On the live `Confirm support ticket` card: facts showed Issue, Environment,
   Impact, Group; clicked `Edit details` → new card; clicked `Cancel` → case
   `79e5b083-4124-4c84-8edd-3c6919dd8136` state `ABANDONED`, `ticket_operations=0`.
   (Confirm ticket creation was not executed against live Zammad; verified in
   the isolated AP fixture suite.)
4. Reloaded/re-logged in another viewport: completed action remained disabled
   on all devices; sibling action also disabled.
5. AP live endpoint `GET /health/ready` healthy; `cards=true` capability on
   Denvoy installation; studio public 8443 → 200; Denvoy public `/` → 200.

## Screenshots

- `docs/qa/playwright-card-desktop.png`
- `docs/qa/playwright-card-mobile.png`
- `docs/qa/interactive-card-resolved-desktop.png`
- `docs/qa/interactive-card-resolved-mobile.png`
- `docs/qa/interactive-confirm-card-desktop.png`
- `docs/qa/interactive-confirm-edit-desktop.png`

## Commits

- Denvoy: `f92651a3ff0bcdeed82880df1d49dcb41c3f6832` (`v0.3.0-interactive-messages`)
- Agent Platform: `87c99586054fb1c595a4e2cd54f7c0359d028fbf` (`demo/core`)
