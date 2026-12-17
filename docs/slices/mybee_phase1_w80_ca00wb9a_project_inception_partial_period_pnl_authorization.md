# W80-CA00W-B.9A: Project-Inception Partial-Period P&L Authorization Reconciliation

## Status

- State: COMPLETE
- Parent: `W80-CA00W-B.9`
- Product source revision: `c6af34ce5aec`
- Owner service: NeX-EOS
- Authority service: NeX-OA
- DB migration: none
- New process, worker, queue, or public API: none

## As-Built Boundary

Temporal Project P&L authorization now uses the intersection of the canonical
AccountingPeriod and hash-verified EOS Project lifecycle in `ACTIVE`,
`INACTIVE`, or `CLOSING` state. Planned Project dates and current-state
inference are not authority sources.

The requester must have complete continuous membership for this entire
Project-attributable interval. Projects active before period start therefore
retain the original full-period rule; an initial member of a mid-period Project
can read that Project's first partial-period aggregate; a later joiner cannot.
`CLOSED` terminates attribution.

Lifecycle evidence hash, membership-range evidence hash, and normalized bounds
are combined into an authorization-interval hash and included in the final
query hash. Existing fresh OA decision, P&L privacy, difference-attack,
stale-projection, cursor, cross-Tenant, and no-implicit-refresh contracts remain
unchanged.

## Acceptance Runner Hardening

The installed acceptance runner was also corrected without changing product
behavior:

1. WB9 phase-tagged extension evidence is projected from the current nested
   Q7A result shape into one canonical `live/post_restart` report shape.
2. Duplicate equivalent nested evidence is admitted; missing or semantically
   conflicting evidence fails closed.
3. Previous WB9 PNG and screen-manifest evidence is cleared before a new run,
   while unrelated operator files are retained.

## Verification

- Focused temporal P&L tests: `42 passed`
- Focused EOS/AE temporal boundary tests: `92 passed`
- Runner and temporal focused tests after hardening: `50 passed`
- Final runner-focused tests: `9 passed`
- Ruff and `git diff --check`: PASS
- EOS Slice Gate: PASS
  - `3363 passed, 90 skipped`
  - statement coverage: `96.49%` (threshold `95.00%`)
  - branch coverage: `94.05%` (threshold `94.00%`)
  - contract validation: PASS (`298` schemas, `325` examples,
    `262` negative examples, `10` OpenAPI documents)
  - Golden Journey transition audit: PASS
  - product dependency audit: PASS
- Canonical OCI release set: PASS
  - `9/9` manifests, `9/9` non-root images
  - `12` background process checks
  - registry push not performed
- AE product runtime image: PASS
  - active profile: `VERIFIED_PRODUCT_RELEASE`
  - NSL package: `0.2.1`
- DGX provider preflight: PASS (`3/3`)
- Protected installed live journey: PASS
  - actual eight-service test PostgreSQL: true
  - actual Playwright: true
  - actual remote generation: true
  - generation model: `Qwen3.8-Flash-Next`
  - live operations: `PROJECT.PROJECT.LIST` current and historical,
    `PROJECT.PROJECT.GET`, `FINANCE.PROJECT_PNL.LIST`,
    `FINANCE.PROJECT_PNL.GET`
  - P&L projection current/verified and not mutated by READ: true
  - restart projection hash/version stable: true
  - zero residue: true
  - screen evidence: `6` uniquely numbered PNG files plus two manifests

## Evidence

- Quality report:
  `reports/quality/w80-ca00wb9a-eos-slice-gate.json`
- OCI report:
  `reports/deployment/canonical-platform-oci-image-build.json`
- AE runtime image report:
  `reports/deployment/canonical-platform-ae-runtime-image.json`
- Protected journey report:
  `reports/deployment/mybee-w80-ca00wb9-temporal-read.json`
- Browser evidence report:
  `reports/deployment/mybee-w80-ca00wb9-temporal-read-browser.json`
- Screenshots:
  `reports/mybee/w80-ca00wb9-temporal-read/`

## Decision

`W80-CA00W-B.9A` is CLOSED. The first AccountingPeriod of a newly activated
Project is now readable only for a subject whose membership covers the entire
authoritative Project-attributable interval. No privacy or historical authority
guard was relaxed. Parent `W80-CA00W-B.9` closure may use this PASS evidence.
