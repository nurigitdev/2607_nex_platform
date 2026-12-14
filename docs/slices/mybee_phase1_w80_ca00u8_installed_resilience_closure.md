# W80-CA00U.8 Installed Resilience Closure

## Status

- State: CLOSED
- Date: 2026-12-15
- Database migration: none
- New product table, queue, endpoint, or worker: none
- Next Slice: `W80-CA00U.9`

## Scope

This Slice closes `TEST_MYBEE_008` by combining the full installed Q1-Q7
journey with an exact-source resilience matrix. It proves restart, replay,
bounded ACK loss, atomic claim, fresh authority revocation, cross-Tenant
denial, immutable lineage, and zero residue without reimplementing those
behaviors in smoke code.

The prior Q8 runner still admitted the historical v1 Live Profile schema. The
active CA00U contract and protected profile are v2, so the runner was corrected
to admit the canonical v2 schema before live execution. The correction is
covered by a source assertion and does not change product runtime behavior.

## Resilience Matrix

The exact-head gate executes the existing generalized product regressions:

1. generalized wait/event restart, ACK-loss redelivery, plan replay, and zero
   residue on actual AE PostgreSQL;
2. immutable Journal replay race and outbox recovery on actual EOS PostgreSQL;
3. atomic accounting role-pool claim and restart projection on actual WC
   PostgreSQL;
4. fresh claim authority revocation and SoD denial;
5. approval authority revocation with zero decision/event mutation;
6. finance authority revocation with zero EOS mutation; and
7. non-blocking reference delivery ACK-loss convergence and response-drift
   rejection.

All seven nodes passed. The receipt is bound to the exact source revision and
is included in the terminal `TEST_MYBEE_008` checkpoint hash set.

## Installed Acceptance

- `TEST_MYBEE_001..008` share one admitted v2 profile and all are `PASSED`:
  PASS
- canonical Compose, OpenBao, RustFS, signed trust, workers, and all eight
  test PostgreSQL databases: PASS
- Q1-Q7 business flow, authenticated Playwright, and DGX generation: PASS
- Budget, Journal, P&L, authority, SoD, cross-Tenant, replay, and privacy
  required checks: PASS
- nested boolean checks: `511`, all true
- pre-activation and post-restart RuntimeJob/WC delivery/EOS outbox counts:
  zero
- database-isolation cleanup and top-level cleanup: zero residue
- exact `TEST_MYBEE_008` checkpoint replay: PASS
- disclosure flags for credentials, contact values, raw prompt, and token:
  clear

## Exact-Head Evidence

- source revision:
  `f00b7a89e1680d356cd9e882e55184dd9fd080fc`
- canonical release-set digest:
  `sha256:d770775e060f5fbbe8c1e6dda31c89c5a919a2d926c9cd612d93bd9a1ed95497`
- AE product runtime image ID:
  `sha256:dd495745607a07d1683ce0e84cd6c6911488d4e812d5e56ac094dfce1858199d`
- resilience receipt:
  `sha256:3a01604d24e8a86cabc50b793b6abe7f44da900bdcbc5a00840dac92187df549`
- operational evidence:
  `sha256:312931e74c8ac3fe6f184f149fda0eea8eda12895ecb8a946f3443fd4626c396`
- screen manifest:
  `sha256:5841476c26ad5e338230bd94a6727d3314de8b67445967b5984bef4660e15d65`
- screenshots: `71`, from `001_platform-tenant-created.png` through
  `071_mybee-m1-w80-ca00q7a-project-pnl-post-restart-002-result.png`
- AE Slice Gate: `7763 passed`, `58 skipped`
- AE coverage: statement `96.30%`, branch `94.13%`

## Evidence Paths

- `reports/deployment/mybee-w80-ca00q8-operational-closure.json`
- `reports/deployment/mybee-w80-ca00q8-operational-evidence.json`
- `reports/deployment/mybee-w80-ca00u8-resilience-matrix.json`
- `reports/deployment/mybee-w80-ca00q8-screen-manifest.json`
- `reports/deployment/canonical-platform-oci-image-build.json`
- `reports/deployment/canonical-platform-ae-runtime-image.json`
- `reports/quality/w80-ca00u8-ae-slice-gate.json`
- `reports/mybee/w80-ca00q7a-project-pnl/`

## Productization Decision

The runner invokes exact, named regressions rather than duplicating their
business logic. The installed journey uses only Web or protected product APIs
for mutation; SQL remains read-only evidence outside isolated regression
schemas. No Tenant, Project, principal, amount, account, outcome, or fixture
identity was added to product code.

`W80-CA00U.8` is CLOSED. `W80-CA00U.9` may promote the mock-free Playwright
journey and ordered `001_` screen manifest as the installed live acceptance.
