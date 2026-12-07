# W80-CA00Q.1B Tenant Business Foundation Profile and Provisioning

## Status

- Slice: `W80-CA00Q.1B`
- Status: `CLOSED`
- Parent Slice: `W80-CA00Q.1` remains `OPEN`
- Remote provider required: no

## Product Boundary

The historical M10 journey created company business master through direct test
seed helpers. That path cannot prove installed-product provisioning. This Slice
replaces the hidden dependency with a versioned, digest-bound
`TenantBusinessFoundationProfile` and a protected EOS coordinator. Neither the
profile nor product code contains `VO00`, employee identities, scenario amounts,
or acceptance-only fixture values.

The profile admits product policy and source identities. A request supplies the
Tenant and company identities, effective date, initial accounting period, and
fresh finance authority evidence. EOS remains the source of record for the
resulting business state.

## Implemented Boundary

1. The admitted profile fixes supported currencies, numbering semantics,
   default NVT behavior, initial accounting-period state, and source-bound COA,
   FX, and D12 contracts. Its semantic digest is checked together with every
   referenced source asset.
2. Two EOS tables persist the foundation header and immutable step receipts.
   They are Tenant-scoped and support partial progress, restart-safe resume,
   exact replay, and semantic-drift rejection.
3. The coordinator composes existing authoritative EOS repositories for Legal
   Entity, default NVT Project, business numbering, accounting period, approved
   COA adoption, and approved FX policy.
4. D12 admission records the approved catalog/template identity only. Required
   WorkCodeSet activation remains an ACTIVE-Project responsibility and is not
   fabricated during Tenant provisioning.
5. Approval thresholds remain required Tenant configuration. The foundation
   does not claim `BUSINESS_READY` from product-wide scenario defaults.
6. Protected EOS APIs and the AE administration facade use canonical
   `tenant:foundation:admin` and `tenant:foundation:read` authority. OA grants
   these scopes to the admitted Platform/Tenant administrative profiles.
7. EOS OCI packaging carries the profile, MyBee catalogs/templates, and approved
   COA source. Image construction validates the profile and fails closed on
   missing assets or digest drift.
8. No credential, token, employee contact data, raw prompt, or private object
   reference is stored in the foundation receipt.

## Persistence and API

- migration: `2562_eos_tenant_business_foundation`
- tables: `eos_tenant_business_foundation`, `eos_tenant_foundation_step`
- EOS commands:
  - `TENANT.BUSINESS_FOUNDATION.PROVISION`
  - `TENANT.BUSINESS_FOUNDATION.GET`
- AE facade: `/api/v1/administration/tenants/{tenant_id}/business-foundations`

## Verification

- profile, migration, coordinator, replay, partial resume, fail-closed branch,
  scope, and cross-Tenant focused tests: `45 passed`
- AE facade forwarding and authority tests: `PASS`
- actual `nex_eos_test` PostgreSQL protected smoke: `PASS`
  - migration head `2562`
  - eight immutable step receipts
  - one Legal Entity, one default NVT Project, and one OPEN accounting period
  - 166 approved COA entries materialized as 88 Tenant accounts and policies
  - one approved FX policy
  - exact replay and zero schema residue
- OpenAPI contract validation and immutable W70 lock reconciliation: `PASS`
- EOS Slice Gate: `2846 passed, 78 skipped`
  - statement `96.82%`, branch `94.94%`
- OA Slice Gate: `1351 passed, 15 skipped`
  - statement `96.34%`, branch `94.59%`
- AE Slice Gate: `7472 passed, 57 skipped`
  - statement `96.40%`, branch `94.42%`
- contract validation, Golden Journey transition audit, and
  demo-to-product dependency audit: `PASS`

## Parent-Slice Decision

The Tenant business-master direct seed gap is closed. `W80-CA00Q.1` remains
open until TEST_MYBEE_001 composes this foundation with the existing protected
Tenant, first Tenant Admin, organization, employee directory, membership,
Role/Group, credential, and login paths and proves one restart-safe product
journey without direct database seed helpers.
