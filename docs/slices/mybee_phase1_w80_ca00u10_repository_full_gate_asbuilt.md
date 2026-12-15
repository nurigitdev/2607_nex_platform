# W80-CA00U.10 Repository Full Gate and Final As-Built

## Status

- State: CLOSED
- Date: 2026-12-15
- Product source revision: `a1d4e11c3716276ca5448dfd0afdaa254f8dd835`
- Database migration: none
- Registry push: not performed
- Parent boundary: `W80-CA00U` CLOSED / AS-BUILT

## Scope

This Slice closes the product-image residue audit, exact-head OCI release set,
Repository Full Gate, and final As-Built freeze for the product-grade stateful
MyBee Q1-Q8 journey. It reuses the installed evidence admitted by `.8` and `.9`;
it does not introduce a second journey engine, fixture-backed product path, or
scenario-specific runtime behavior.

## Exact-Head Release Set

The canonical build completed against the clean implementation revision above.

- canonical OCI artifacts: `9`
- image manifests: `9`
- non-root images: `9`
- background/package checks: `12`
- build-input digest:
  `sha256:5972fa3a23d21b6bf1603286be89b3499361c93014abd0bc65f87b7be176df56`
- release-set digest:
  `sha256:8a9ea12dc6dbc4220c8a86f52cde7a022b61f13719b552de624c69ed95488a43`
- source paths and runtime values in manifest: absent
- registry push: false

The separately admitted AE product runtime is
`nex-platform-canonical/nex-ae-product-runtime:a1d4e11c3716-ca00u10`.
Its image ID is
`sha256:5f381f8d55602e1ca630e79ebe24fd1154fda4c44619c56567c059c1b89bf9d9`,
its runtime user is `65532:65532`, and its evidence hash is
`sha256:f46c1ddd55ee19edf933c6ed95bb05d724dfad50b9e899655d6386eaa54b3d05`.
The runtime is a verified generalized product release and has no historical
scenario dependency.

## Repository Full Gate

Run ID: `w80-ca00u10-exact-head-r3-20261215`

- profile: `ca00i7`
- maximum owner lanes: `2`
- full test phase: PASS in `3191.272s`
- owner-service lanes: `22,842 passed`, `181 skipped`, no failures
- serial integration: `2,095 passed`, `35 skipped`, no failures
- repository-concurrent: `693 passed`, `3 skipped`, no failures
- repository-protected: `388 passed`, `6 skipped`, no failures
- contract validation: `286` schemas, `325` examples, `262` negative
  fixtures, `10` OpenAPI documents
- frontend Node tests: `444 passed`
- frontend Vitest tests: `250 passed`
- Full Web acceptance: `6` journeys, `71` checks, `16` screenshots
- transition audit: PASS, no findings

Coverage retained the frozen thresholds without changing their values:

| Scope | Statement | Branch |
| --- | ---: | ---: |
| Repository aggregate | `96.01%` | `94.50%` |
| Product code | `98.00%` | `96.23%` |
| Smoke/test harness | `93.55%` | `91.39%` |

The final margin was obtained with current product and harness rejection,
malformed-response, projection, and admission tests. Production behavior was
not weakened and coverage files remained owner-scoped.

## Productization and Residue Closure

- canonical product files inspected: `952`
- fixture/demo dependency findings: `0`
- active canonical product paths clean: PASS
- Q1-Q8 source inventory: Class A `9`, issues `0`
- active imports or configuration selecting fixture-backed new work: none
- Golden A selection quarantine: PASS
- historical compatibility modules: retained only under explicit replay or
  retirement classification
- installed Q1-Q8 screenshots: `71`, contiguous `001_..071_`, manifest-bound
- queue, outbox, wait, object, and business residue: zero

Historical live/PostgreSQL release-tail checks that require explicit opt-in
environment variables remained reported as `SKIPPED`. They are not substitutes
for the actual PostgreSQL, RustFS, Playwright, restart/replay, and DGX evidence
already admitted by `.8` and `.9`.

## Corrective Audit Trail

The first closure attempts correctly detected three stale baselines:

1. test ownership inventory digest;
2. AE/EOS OpenAPI hashes in the platform lock; and
3. aggregate statement coverage at `95.97%`, below the unchanged `96.00%`
   floor.

The ownership and contract locks were regenerated from current repository
inventory. Focused active-branch tests added `83` covered statements and raised
the exact-head result to `96.01%` statement and `94.50%` branch coverage. The
final run then completed with exit code `0`.

## Evidence

- `reports/quality/parallel/w80-ca00u10-exact-head-r3-20261215/`
- `reports/coverage/coverage-hotspots.json`
- `reports/quality/demo-product-dependency-audit.json`
- `reports/deployment/canonical-platform-oci-image-build.json`
- `reports/deployment/canonical-platform-ae-runtime-image.json`
- `reports/deployment/mybee-w80-ca00u9-live-acceptance.json`
- `reports/deployment/mybee-w80-ca00u8-resilience-matrix.json`

Known non-blocking warnings remain the Starlette/httpx deprecation and the
frontend bundle-size warning. They do not alter the CA00U acceptance decision.

`W80-CA00U.10` and the parent `W80-CA00U` boundary are CLOSED. W80 may proceed
from this frozen product-grade installed baseline.
