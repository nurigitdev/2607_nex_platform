# W80-CA00M.4 Tenant Role/Group Administration Facade

## Status

IMPLEMENTED / NEX-OA SLICE GATE PASSED

## Product Boundary

- OA remains the source of truth for Tenant roles, groups, group membership,
  group-role assignment, effective authorization, and immutable authorization
  events.
- AE reaches this boundary through signed service calls carrying both
  `service:call` and the operation-specific
  `tenant.authorization:admin` or `tenant.authorization:read` scope.
- Every request also carries a human actor Tenant and subject binding. The
  actor must hold the matching active Tenant authority in the same Tenant.
- Tenant Administrators cannot modify the reserved `tenant-admin` role or
  `tenant-admins` group and cannot grant Platform, service, lifecycle,
  bootstrap, or administrative scopes.
- Effective-authorization preview exposes grants and revision lineage only; it
  does not provide access to Tenant business content.

## Implementation

- Added the Tenant authorization administration service and protected route
  family for snapshot, role/group/member/assignment mutation, effective
  authorization preview, and immutable event reads.
- Reused `oa_roles`, `oa_groups`, `oa_group_members`, `oa_group_roles`, and
  `oa_authz_events`; no migration or new table was added.
- Extended the existing authorization repository with bounded administration
  snapshots and deterministic command replay receipts. Exact replay returns
  the original wire-safe response, while command identity reuse with changed
  semantics fails with conflict.
- Preserved legacy authorization callers by making command replay optional at
  the generic repository boundary.
- Added canonical AE-to-OA trust scopes and OpenAPI `0.0.0-w80-ca00m4`
  contracts. Scope syntax now consistently accepts multi-segment product
  scopes such as `finance:document:read`.
- Declared the new runtime routes as static paths so the repository contract
  drift audit can compare implementation and OpenAPI operations directly.

## Verification

- Focused authorization facade, repository, service, and contract regression:
  `61 passed` before final branch hardening.
- Final focused facade and repository hardening: `28 passed`.
- SQL restart replay, semantic conflict, bounded snapshot, malformed receipt,
  and repository-unavailable paths passed.
- Contract validation passed: `281` schemas, `322` examples, `260` negative
  examples, and `10` OpenAPI documents.
- NeX-OA Slice Gate passed: `1342 passed`, `14 skipped`.
- NeX-OA statement coverage: `96.69%`, above the W80-CA00M.3 baseline and
  required floor of `96.60%`.
- NeX-OA branch coverage: `95.16%`, above the W80-CA00M.3 baseline and
  required floor of `95.10%`.
- Modified authorization repository coverage reached `100%`; the new Tenant
  authorization facade reached statement `100%` and branch `99%`.
- Golden-journey transition audit and demo/product dependency audit passed.
- Ruff formatting/lint and `git diff --check` passed.

The skipped PostgreSQL tests are the existing protected-smoke opt-in set.
W80-CA00M.8 remains responsible for actual cross-service PostgreSQL,
Playwright, cross-Tenant denial, zero-residue, and admitted two-lane Full Gate
closure.
