# ADR-003 — Invitation-only onboarding and contact policy

Status: accepted for Gate A · Date: 2026-12-14

## Context

The product must let ordinary new people register, become contacts and chat
without an engineer writing rows, while the PRD forbids public self-registration
and tenant admins must not read chats they are not members of. The original
build had invite redemption for new users but no path for an existing account to
join a second tenant, no Admin member/contact UI, and no contact request flow.

## Decision

1. **Registration stays invitation-only.** There is no public sign-up form. An
   invitation token is bound to one email, tenant, purpose and expiry; it is
   consumed once in a transaction. The login page accepts a pasted link or code
   and shows only a masked email and tenant name before redemption.
2. **Existing accounts accept separately.** `POST /auth/invitations/accept`
   requires an authenticated session with the same email. It never overwrites a
   password and never creates a duplicate user. A disabled membership is not
   silently re-enabled.
3. **The first tenant admin comes from the platform operator.** The operator has
   no tenant membership and lands on **Platform → Create organisation**, which
   creates the tenant and returns a one-time admin invitation. This keeps tenant
   creation out of the hands of tenant admins.
4. **Contacts are deny-by-default.** Tenant policy is `admin_only` unless
   explicitly changed. In `admin_only`, only a tenant admin can create a
   canonical bidirectional contact grant. In `mutual_invite`, a human can create
   a high-entropy, expiring, single-use contact link; the recipient redeems it
   into a pending request and the issuer must accept before a grant exists.
   There is no tenant-wide directory search.
5. **Contact revocation blocks new DMs.** Existing history remains readable only
   where the user still has a valid conversation membership; revocation does not
   delete messages or remove group memberships. This is the conservative default
   pending a product decision on history semantics.
6. **Admin visibility is limited.** Tenant admins can manage members and contact
   grants but cannot read a DM they are not a member of; every admin route is
   tenant-scoped and audited.

## Consequences

- A fresh tenant needs one operator action and one admin invitation, then all
  ordinary onboarding is UI-driven.
- The `mutual_invite` policy is an explicit product opt-in, not a global public
  registration feature.
- Cross-tenant admin password reset is blocked (409) until a product-approved
  recovery policy exists; the current trust boundary is documented in
  `docs/security.md`.
- Contact request/invite tokens are hashed at rest and never logged.
