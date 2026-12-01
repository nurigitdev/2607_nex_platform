# W80-CA00M.3 Tenant User Soft Lifecycle and Access Audit

## Status

IMPLEMENTED / NEX-OA SLICE GATE PASSED

## Product Boundary

- OA remains the authoritative source for Tenant user identity, membership,
  credential, session, group grant, and access-audit state.
- Tenant Administrators may create and update users, suspend access, and
  reactivate users only inside their Tenant. No API physically deletes a user.
- Suspension atomically disables the subject and Tenant membership, disables
  local credentials, revokes active sessions, and disables active group
  memberships. Reactivation restores subject and membership activity but
  requires a credential password reset and does not silently restore groups.
- Self-suspension, cross-Tenant administration, stale revisions, unknown
  users, command semantic conflicts, and suspension of the last active Tenant
  Administrator fail closed.
- Administrative commands are hash-bound and exact-replay safe through the
  existing `oa_admin_event` ledger. Authentication activity remains in the
  existing append-only `oa_auth_events` ledger.

## Access Audit Contract

- Added explicit successful logout, user logout revocation, administrator
  revocation, credential-change revocation, idle expiry, and absolute expiry
  event identities.
- Tenant audit projection is subject-filterable, bounded, and excludes raw
  tokens, passwords, and arbitrary secret payloads.
- The user logout route preserves the existing OA session API admission:
  signed `service:call` authorization. It does not introduce an incompatible
  service-token scope during this Slice.
- Idle and absolute expiry causes are derived from their authoritative
  timestamps before the persisted `EXPIRED` state is used as a fallback, so
  the original expiry cause is not lost during introspection refresh.

## Implementation

- Added in-memory and SQLAlchemy Tenant user administration repositories,
  typed command builders, deterministic hashes, optimistic revision checks,
  replay receipts, and fail-closed errors.
- Added protected create, update, lifecycle transition, access-event query,
  and explicit logout routes to the OA runtime and canonical OpenAPI.
- Reused `oa_subjects`, `oa_tenant_memberships`, `oa_local_credentials`,
  `oa_user_sessions`, `oa_group_members`, `oa_admin_event`, and
  `oa_auth_events`; no migration or new table was added.
- Added Tenant identity-administration and audit-read scopes to canonical
  AE-to-OA service trust.
- Corrected SQL user projection so subject and membership revisions remain
  distinct throughout update, suspend, reactivate, and replay operations.

## Verification

- Focused W80-CA00M.3 tests: `21 passed` before final lifecycle-loop and
  expiry-cause hardening; related final session and Slice tests: `40 passed`.
- New Tenant user administration modules focused statement/branch coverage:
  `98%` combined before the final branch hardening; the domain module reached
  `99%` in the service Slice Gate.
- Related OA auth-event, session, drift, W80-CA00M.2, and W80-CA00M.3
  regression: `70 passed` before the final hardening pass.
- Contract validation: passed (`281` schemas, `322` examples, `260` negative
  examples, `10` OpenAPI documents).
- NeX-OA Slice Gate: `1328 passed`, `14 skipped`.
- NeX-OA statement coverage: `96.60%`, above the W80-CA00M.2 baseline of
  `96.47%`.
- NeX-OA branch coverage: `95.10%`, above the W80-CA00M.2 baseline of
  `94.86%`.
- Golden-journey transition audit and demo/product dependency audit: passed.
- Ruff formatting/lint and `git diff --check`: passed.

The skipped PostgreSQL tests are the existing protected-smoke opt-in set.
W80-CA00M.8 remains responsible for the actual cross-service PostgreSQL and
Playwright protected gate.
