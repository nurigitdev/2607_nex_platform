# W80-CA00M.9D Tenant Organization Administration and Leadership Assignment Closure

**Status:** CLOSED

**Date:** 2026-12-02

## Boundary

Tenant organization administration is now available through the installed
OA -> AE -> EOS trust path. EOS remains the organization system of record,
OA remains the identity and authorization system of record, and AE exposes a
same-origin administration facade without duplicating organization state.

The boundary supports organization units, positions, user memberships, and
leadership assignments. Organization data is lifecycle-managed rather than
physically deleted. Cross-Tenant access, inactive references, organization
cycles, and ambiguous active primary memberships fail closed.

## Implementation

- Added `eos_org_membership` for Tenant-scoped PRIMARY/SECONDARY organization
  membership while reusing the existing organization-unit, position, and
  position-assignment structures.
- Extended EOS organization services with snapshot, unit revision,
  membership assignment/transition, leadership assignment/transition,
  cycle prevention, and nonempty-unit deactivation protection.
- Added protected EOS organization administration APIs and OpenAPI contracts.
  Only the authenticated AE service caller may invoke the service boundary.
- Added OA scopes `tenant:organization:read` and
  `tenant:organization:admin`, including Tenant Admin effective-authority
  projection and EOS route admission.
- Added the AE administration facade and a Tenant-bound Web client contract.
- Added the Tenant administration `Organization` view for organization tree,
  membership, position, and leadership management.
- Re-attested the immutable W70 EOS contract admission, D04/D12 Skill
  manifests, product bundle locks, platform compatibility lock, and W70
  foundation receipt after the EOS OpenAPI expansion. Existing tool operation
  identities and business behavior were not changed.

## Verification

- contract validation: `PASS` (`281` schemas, `322` examples, `260` negative
  examples, `10` OpenAPI documents)
- focused EOS/AE/OA organization regression: `39 passed`
- existing EOS organization/leadership and AE facade regression: `95 passed`
- actual EOS test PostgreSQL migration, lifecycle, restart, and zero-residue
  smoke: `1 passed`
- EOS Slice Gate: `2681 passed`, `77 skipped`, statement `96.37%`, branch
  `94.18%`
- OA Slice Gate: `1347 passed`, `15 skipped`, statement `96.52%`, branch
  `94.90%`
- AE API Slice Gate: `7241 passed`, `57 skipped`, product statement `96.97%`,
  product branch `94.80%`
- AE Web component regression: `8 passed`
- AE Web TypeScript check: `PASS`
- AE Web Slice Gate: `297 passed`, statement `97.78%`, branch `97.28%`
- immutable W70 contract, catalog, bundle-lock, and foundation regression:
  `169 passed` plus `113 passed`; regenerated foundation gate `PASS`
- contract, ownership, Golden Journey transition, and demo/product dependency
  audits: `PASS`

Remote model providers were not required or contacted.
