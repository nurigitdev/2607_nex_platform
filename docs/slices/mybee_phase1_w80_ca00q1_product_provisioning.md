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

- Focused Python tests: PASS, 14 tests.
- AE API Slice Gate: PASS, 7,486 passed and 57 protected opt-in tests skipped;
  statement coverage `96.40%`, branch coverage `94.42%`.
- `administration_facade.py` focused coverage: statement `99.55%`, branch
  `96.43%`.
- AE Web Slice Gate: PASS, 297 tests; statement coverage `97.78%`, branch
  coverage `97.28%`.
- Ruff, TypeScript, contract, ownership, dependency, and source-admission
  checks: PASS.
- Canonical OCI release set: PASS, 9/9 images, complete-release-set digest
  `sha256:b837b102e0759d5e287aefc31b626d005e0aeada924794ab27f1e2949ebbf4a5`.
- AE product runtime image: PASS, image ID
  `sha256:0722d402aead2bbd1223562d2c700f63e9e1025d194a3045f81bc6070d8e284f`.
- Installed acceptance: PASS against all 8 actual test PostgreSQL databases
  with 229 current migrations, canonical Compose, OpenBao, RustFS, and
  Playwright.
- Product provisioning: PASS with 1 Tenant, 1 legal entity, 6 organization
  units, 8 users and memberships, 8 credentials, 8 employee profiles, and 5
  leadership position assignments.
- Authority and SoD: PASS for requester, business approver, and accounting
  approver separation.
- Restart/replay: PASS. All 8 users reauthenticated, identity and business
  state remained stable, the login audit advanced from 9 to 17 records, the
  stage receipt exact-replayed, and signed worker token bootstrap/heartbeat
  renewed.
- Queue and cleanup: PASS. AE runtime, WC delivery, and EOS outbox counts
  remained zero; isolated schemas were removed with zero residue.
- Evidence: PASS, 8 protected screenshots and sanitized reports at
  `reports/mybee/w80-ca00q1-product-provisioning/` and
  `reports/deployment/mybee-w80-ca00q1-product-provisioning.json`.

## Status

CLOSED on 2026-12-08 at source head `aa8ccd4051cf`. `TEST_MYBEE_001` is now a
product-path installation receipt rather than historical seed evidence. The
profile remains data-driven, no remote provider was required or contacted,
and no Tenant, employee, organization, or scenario value was introduced into
product runtime code.
