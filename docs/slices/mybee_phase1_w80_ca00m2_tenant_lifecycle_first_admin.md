# W80-CA00M.2 OA Tenant Lifecycle and First Tenant Administrator

## Status

IMPLEMENTED / NEX-OA SLICE GATE PASSED

## Product Boundary

- OA is the authoritative source for Tenant lifecycle, Platform Administrator
  grants, Tenant membership, and the first Tenant Administrator baseline.
- Tenant provisioning atomically creates the Tenant, active first subject,
  active membership, Tenant Admin role/group membership, authority scopes, and
  append-only administrative receipt in one PostgreSQL transaction.
- Tenant lifecycle is `ACTIVE -> SUSPENDED -> ACTIVE` or `ACTIVE/SUSPENDED ->
  RETIRED`. `RETIRED` is terminal and no physical Tenant deletion is exposed.
- Reactivation fails closed unless the Tenant still has an active Tenant Admin.
- Command identity and semantic hash provide exact replay; reuse of a command
  identity with different semantics is rejected.

## Scope Compatibility Decision

The W80-CA00M.1 contract retains semantic scope families such as
`platform:tenant:admin`. Existing OA signed-token validation admits exactly one
resource/action separator, so the canonical runtime token is deterministically
serialized as `platform.tenant:admin`. The semantic identity is not weakened;
the runtime/storage spelling is an OA-owned compatibility representation.

## Implementation

- Added migration `2559_oa_tenant_administration.sql`:
  - lifecycle state/revision and timestamps on `oa_tenants`;
  - `oa_platform_grant` for cross-Tenant Platform authority;
  - `oa_admin_event` for append-only lifecycle, grant, and replay evidence.
- Added in-memory and SQLAlchemy administration repositories, service-level
  command validation, stable identifiers, optimistic lifecycle concurrency,
  anti-lockout checks, and typed fail-closed errors.
- Added installation-bounded first Platform Admin bootstrap followed by active
  Platform Admin revalidation for every subsequent management command.
- Added internal Platform grant bootstrap, Tenant provision, and lifecycle
  transition routes to OA runtime and canonical OpenAPI.
- Added the Platform Tenant administration scope to canonical AE-to-OA service
  trust. Browser role labels remain non-authoritative.
- Reconciled the OA contract-drift inventory back to its pre-Slice known drift
  count by documenting all three new runtime operations.

## Verification

- Focused Slice tests: `16 passed` after canonical OpenAPI admission.
- Focused trust, migration, and administration regression: `118 passed` before
  OpenAPI reconciliation; focused contract regression: `36 passed`.
- Contract validation: passed (`281` schemas, `322` examples, `260` negative
  examples, `10` OpenAPI documents).
- NeX-OA Slice Gate: `1307 passed`, `14 skipped`.
- NeX-OA statement coverage: `96.47%` (`95.00%` threshold), above the W80-CA00M.1
  baseline of `96.46%`.
- NeX-OA branch coverage: `94.86%` (`94.00%` threshold), above the W80-CA00M.1
  baseline of `94.83%`.
- Golden-journey transition audit and demo/product dependency audit: passed.
- Ruff, OpenAPI validation, and `git diff --check`: passed.

The PostgreSQL skips are the existing protected-smoke opt-in set. Actual OA
PostgreSQL lifecycle and cross-service acceptance remains assigned to
W80-CA00M.8; this Slice validates the SQL repository with an isolated database
smoke and preserves the production PostgreSQL transaction boundary.
