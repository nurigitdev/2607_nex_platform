# W80-CA00Q.1 Product Provisioning

## Objective

Close `TEST_MYBEE_001` through installed product paths. The Slice creates a
Tenant, its first administrator, the admitted EOS business foundation,
organization hierarchy, users, authority, credentials, and employee directory
profiles without direct business-table writes or scenario-specific product
logic.

## Product Boundary

- The protected live profile supplies Tenant, legal-entity, organization,
  actor, authority-profile, and contact inputs.
- Platform administration creates the Tenant and first administrator.
- OA's bootstrap-bound credential activation route creates restart-safe local
  credentials without returning or persisting the raw initial password.
- The authenticated Tenant administrator invokes the existing AE facades for
  EOS business foundation, organization, Employee Directory, and OA users.
- Business approver and accounting approver authority is admitted through the
  existing OA human authority profiles. Project committee decisions remain an
  EOS/WC fresh-authority concern exercised by `W80-CA00Q.2`.
- Read-only PostgreSQL evidence verifies SoR counts, privacy, and leadership
  bindings. It never creates business state.
- The browser runner is profile-driven. Product runtime code contains no
  `TEST_MYBEE_*`, `VO00`, employee, organization, or scenario fixture values.

## Installed Acceptance

The runner is
`scripts/deployment/run_mybee_w80_ca00q1_product_provisioning.py`. It composes
the canonical Docker release set and executes four browser phases:

1. `platform`: Platform Admin creates the Tenant and first administrator;
2. `provision`: the Tenant Admin creates the business foundation,
   organizations, users, leadership, and Employee Directory profiles;
3. `verify`: every actor authenticates and role-appropriate authority and SoD
   are checked;
4. `post-restart`: users authenticate again, PostgreSQL state is reconciled,
   and the stage checkpoint is exact-replayed.

Secrets and raw contact values are excluded from reports. Screenshots are
stored under `reports/mybee/w80-ca00q1-product-provisioning/` with restricted
permissions.

## Verification

- Focused Python tests: PASS, 29 tests including the CA00Q.0 compatibility
  baseline.
- AE Web TypeScript check: PASS.
- AE Web Node tests: PASS, 434 tests.
- AE Web React tests: PASS, 231 tests.
- Ruff check and format: PASS.
- Source admission: PASS.
- Canonical OCI build, actual PostgreSQL, Compose, Playwright, restart/replay,
  Slice Gate, and zero-residue evidence: pending the source-bound installed
  execution.

## Status

IMPLEMENTED, INSTALLED ACCEPTANCE PENDING. The implementation commit is
created before OCI build because the canonical builder correctly rejects a
dirty build context. The final As-Built update records the immutable image and
installed acceptance receipts.
