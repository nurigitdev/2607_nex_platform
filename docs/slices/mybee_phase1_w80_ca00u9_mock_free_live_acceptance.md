# W80-CA00U.9 Mock-Free Installed Live Acceptance

## Status

- State: CLOSED
- Date: 2026-12-15
- Product runtime change: none
- Database migration: none
- Next Slice: `W80-CA00U.10`

## Scope

This Slice promotes the passing Q1-Q8 installed evidence into the canonical
mock-free Playwright acceptance. A dedicated admission runner verifies the
source inventory, operational receipt, checkpoint inventory, PNG sequence,
file sizes, and SHA-256 digests rather than trusting a screenshot count alone.

## Acceptance

- Class A installed journey inventory: `9`
- Class A route interception: none
- Class A direct SQL business mutation: none
- Class A direct product repository import or indirect seed helper: none
- actual Compose, eight test PostgreSQL databases, Playwright, and DGX: PASS
- `TEST_MYBEE_001..008`: all `PASSED`
- operational and resilience checks: PASS
- screenshots: `71`, contiguous from `001_` through `071_`
- every PNG exists, is non-empty, and matches its size/hash receipt: PASS
- credential, contact, raw-prompt, and token disclosure flags: clear

The optional natural-language IA segment contacted the admitted DGX generation
provider. Provisioning, administration, approvals, accounting, and resilience
remain provider-neutral and are not hidden behind a network mock.

## Evidence

- acceptance receipt:
  `sha256:e5ed3315081a2ec405cff328ca3670e681942360dee28d0b4dfc72afe8bcc851`
- installed source revision:
  `f00b7a89e1680d356cd9e882e55184dd9fd080fc`
- journey run ID: `ca00u8-r3-20261215`
- screen manifest:
  `sha256:5841476c26ad5e338230bd94a6727d3314de8b67445967b5984bef4660e15d65`
- first capture: `001_platform-tenant-created.png`
- last capture:
  `071_mybee-m1-w80-ca00q7a-project-pnl-post-restart-002-result.png`

Paths:

- `scripts/quality/run_mybee_w80_ca00u9_live_acceptance.py`
- `reports/deployment/mybee-w80-ca00u9-live-acceptance.json`
- `reports/quality/w80-ca00u9-source-inventory.json`
- `reports/deployment/mybee-w80-ca00q8-screen-manifest.json`
- `reports/mybee/w80-ca00q7a-project-pnl/`

## Verification

- focused acceptance and Q8 regression: `15 passed`
- source inventory: PASS, `class_a=9`, `class_b=1`, `issues=0`
- installed live admission: PASS, `class_a=9`, `screens=71`
- inherited exact product baseline from `.8`: AE Slice Gate `7763 passed`,
  statement `96.30%`, branch `94.13%`

The Class B focused UI route mock remains explicitly classified and is not
used as installed acceptance. No product code, table, queue, worker, endpoint,
fixture fallback, or runtime policy was introduced.

`W80-CA00U.9` is CLOSED. `W80-CA00U.10` may run residue closure, the
Repository Full Gate, and the final As-Built freeze.
