# ADR-004 — Single-workspace deployment and self-registration

Status: accepted 2026-12-14 · Issue: #1

## Context

The first Gate A build exposed multiple tenants: a Platform console created
tenants, users could belong to several, and the client offered a tenant switch.
The product direction is now one deployment per customer. Multiple customers
must use separate servers/databases, not one shared instance. Ordinary people
must be able to register themselves instead of waiting for an invitation.

## Decision

1. **One workspace per deployment.** `SINGLE_TENANT=true` is the default. The
   deployment has one workspace identified by `INSTANCE_SLUG`; the `tenants`
   table remains as an internal storage boundary so the existing foreign keys,
   migrations, agent API and tests do not need a risky full rewrite. It is not a
   user-facing tenancy feature.
2. **No tenant UI.** In single-tenant mode `/me` returns only the instance
   workspace, the Profile tenant switcher is hidden, and
   `POST /platform/tenants` is rejected with 403. The operator console is not
   part of the product.
3. **Self-registration is public by default.** `POST /auth/register` creates a
   user, membership, principal and session in the instance workspace. Duplicate
   email is 409, passwords are at least 12 characters, and the route is
   rate-limited. `ALLOW_PUBLIC_SIGNUP=false` closes it.
4. **Admin bootstrap.** If `INSTANCE_ADMIN_EMAIL` is configured, that email
   becomes admin on registration. If it is empty, the first registered user is
   admin; after an admin exists every later registration is a member.
5. **New workspaces allow self-service contacts.** `contact_policy` defaults to
   `mutual_invite` for a new single workspace: a member can share a one-time
   contact link after the other person self-registers. An admin can switch to
   `admin_only`. Admin grants remain available.
6. **Invitations remain.** Admin invitation links still work for onboarding
   people who should not self-register. The two entry points are compatible.
7. **No email verification yet.** There is no SMTP dependency in the deployment;
   this is documented as a security limitation. Public registration is not a
   replacement for a formal identity-verification policy.

## Consequences

- A new deployment needs only `INSTANCE_SLUG`, `INSTANCE_NAME` and
  `INSTANCE_ADMIN_EMAIL`; no Platform operator or demo seed is required.
- Existing multi-tenant deployments can still run with `SINGLE_TENANT=false` for
  migration/testing, but that is not the product configuration.
- Removing `tenant_id` from the schema remains a separate, larger refactor. The
  singleton workspace meets the product requirement without that migration.
- Agent identity binding (for example SF) is intentionally out of scope and
  will get its own authenticated binding flow and issue.
