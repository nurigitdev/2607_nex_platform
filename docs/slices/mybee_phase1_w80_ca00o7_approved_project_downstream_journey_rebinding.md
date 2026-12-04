# W80-CA00O.7 Approved Project Downstream Journey Rebinding

## Status

- State: CLOSED
- Date: 2026-12-04
- Remote provider: not required for this source and regression Slice
- Database migration: none
- Protected installed execution: reserved for W80-CA00O.8

## Product Boundary

The installed tenant-to-Journal runner no longer accepts a pre-seeded ACTIVE
Project as downstream business identity. It now performs the following product
flow before starting the existing proposal, spend, evidence, voucher, and
Journal journey:

1. an authenticated applicant creates and submits a Project application;
2. the applicant, Project Manager, and initial members remain distinct typed
   identities;
3. the configured committee stages decide the application sequentially through
   the existing approval inbox;
4. final approval creates the ACTIVE Project, registration Project Code,
   memberships, Project-company binding, entitlement synchronization, and
   Project Agent synchronization through existing product services;
5. the runner reads the authoritative approved Project from EOS and replaces
   the downstream Project selector with its registration Project Code.

No M1, tenant, Project count, Project Code, member, or allocation fixture was
added to product code. The runner retains only prerequisite master-data
provisioning. The final Project-company binding is created in the same EOS
transaction as the authoritative Project and membership state, using the
company selected from a tenant-scoped ACTIVE LegalEntity reference API.

## Contract Changes

- `PROJECT.COMPANY_REFERENCE.LIST` is a canonical admitted operation.
- Project application create and revise contracts require an ACTIVE,
  same-Tenant `company_id`.
- EOS and AE expose protected company-reference list endpoints; the browser
  selects a user-facing company code and name instead of entering a UUID.
- The final approval path persists the existing ProjectCompanyBinding without
  adding a table or queue.
- OpenAPI, D04/D12 manifests, product capability registry, immutable bundle
  locks, and the W70 foundation receipt were regenerated as one digest chain.

## Installed Journey Rebinding

The Playwright runner has an explicit `project` phase. It captures applicant
draft/submission, committee stage decisions, ACTIVE registration, and readiness
before exposing `admittedApprovedProject`. The Python installed runner then
reads the exact EOS authority row and derives the downstream journal prompt
from that Project Code. Source admission rejects a scenario that starts before
this authority binding exists.

Actual cross-service execution, restart/replay, screenshot collection, and
zero-residue validation are not claimed by this Slice. They are the protected
acceptance owned by W80-CA00O.8.

## Verification

- Focused EOS/AE/runtime tests: `121 passed, 2 skipped`
- Installed browser-runner unit tests: `6 passed`
- Focused Project application React tests: `7 passed`
- AE Web full React regression: `226 passed`
- W70 contract/manifest/registry/foundation regression: `169 passed`
- EOS Slice Gate: PASS; statement `96.61%`, branch `94.47%`
- AE Slice Gate: `7365 passed`, `57 skipped`; statement `96.33%`, branch
  `94.28%`; ownership-scoped product statement `96.89%`, branch `94.55%`
- Contract validation: `281` schemas, `322` examples, `260` negative examples,
  and `10` OpenAPI documents passed
- AE Web production build: PASS; the existing bundle-size and module-directive
  warnings remain non-blocking
- `git diff --check`: PASS

