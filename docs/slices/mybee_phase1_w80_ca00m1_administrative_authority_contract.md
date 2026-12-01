# W80-CA00M.1 Source Inventory and Administrative Authority Contract

## Status

IMPLEMENTED / NEX-OA SLICE GATE PASSED

## Product Boundary

- Froze distinct `PLATFORM` and `TENANT` administrative domains. A
  `TENANT_ADMIN` is Tenant-bound and cannot receive shared-deployment control.
- Separated observation, control, and administration scopes. Browser role
  labels are compatibility hints and never authoritative route admission.
- Preserved OA as identity and authorization authority, AG as operations
  authority, MO as model-capability source, CX as content/storage source, and
  AE API as the same-origin projection boundary.
- Prohibited administrative authority from implying access to raw prompts,
  documents, payroll detail, secrets, provider endpoints, or other protected
  business content.
- Recorded the current AG, AE API, and AE Web generic `admin/operator`
  consumers as bounded compatibility surfaces with explicit retirement rules.

## Storage-Fit Decision

- `oa_tenants`: alter in W80-CA00M.2 for lifecycle revision and semantic state.
- `oa_platform_grant`: add in W80-CA00M.2 for cross-Tenant human Platform
  authority; Tenant-local role replication is forbidden.
- `oa_admin_event`: add in W80-CA00M.2 as the append-only lifecycle, grant,
  idempotency, and administrative audit receipt.
- Reuse `oa_roles` and the existing group/member/assignment authorities for
  Tenant administration.
- Reuse `oa_subjects`, memberships, credentials, and sessions for soft user
  lifecycle.
- Reuse `oa_auth_events` and extend its taxonomy instead of creating a second
  authentication-security ledger.
- All admitted new table names are below 30 characters. This Slice adds no
  migration, API route, or remote-provider dependency.

## Implementation

- Added an immutable administrative authority contract containing actor,
  scope, delegation, route, data-origin, storage-fit, and legacy-surface
  inventories.
- Added fail-closed validation for malformed, duplicate, cross-domain,
  non-delegable, browser-direct, private-payload, and unknown-source entries.
- Added a deterministic contract digest through the shared
  `nex_runtime.semantic_hashes` implementation.
- Added a source-backed guard that detects removal or silent mutation of the
  three known generic administrative compatibility surfaces.

## Verification

- Focused contract tests: `23 passed`.
- Contract module statement/branch coverage: `100% / 100%`.
- NeX-OA Slice Gate: `1291 passed`, `14 skipped`.
- NeX-OA statement coverage: `96.46%` (`95.00%` threshold).
- NeX-OA branch coverage: `94.83%` (`94.00%` threshold).
- Contract validation: passed (`281` schemas, `322` examples, `260` negative
  examples, `10` OpenAPI documents).
- Golden-journey transition audit and demo/product dependency audit: passed.
- Ruff formatting/lint and `git diff --check`: passed.

The PostgreSQL skips are the existing protected-smoke opt-in set and are not
required by this contract-only Slice. W80-CA00M.2 may now implement the
admitted Tenant lifecycle, Platform grant, administrative event, atomic first
Tenant Admin, anti-lockout, and idempotency boundaries.
