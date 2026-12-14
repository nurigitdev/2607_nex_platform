# W80-CA00U.7 Budget, Actual, and Project P&L Reconciliation

## Status

- State: CLOSED
- Date: 2026-12-15
- Database migration: none
- New table, queue, or product endpoint: none
- Next Slice: `W80-CA00U.8`

## Scope

This Slice closes `TEST_MYBEE_007` by reconciling the approved Project Budget,
Budget Commitment/Consumption state, immutable PostedJournal sources, and the
current Project P&L projection. The reconciliation is derived from
authoritative EOS rows and uses SQL only for read-only evidence. It does not
encode a Tenant, Project, account, amount, source count, or expected ratio.

## Acceptance Matrix

- one current Project and accounting-period scope is resolved: PASS
- the typed `FINANCE.PROJECT_PNL.RECONCILE` binding matches the request: PASS
- every P&L source is an immutable direct PostedJournal line: PASS
- Budget Consumption Journal identities equal the P&L source Journal set:
  PASS
- approved Budget equals reserved plus committed plus posted plus available:
  PASS
- Budget posted/consumed amount equals P&L direct cost: PASS
- Project and functional currency agree across Budget and P&L: PASS
- Budget residual is non-negative: PASS
- P&L projection is `CURRENT` and `VERIFIED`: PASS
- cross-Tenant projection access is absent: PASS
- payroll-sensitive detail is absent from the Project projection: PASS
- IA result publication succeeds without exposing the raw prompt: PASS
- exact replay and restart preserve Budget counts, reconciliation summary,
  projection hash/version, source count, and checkpoint identity: PASS
- actual PostgreSQL, RustFS, DGX, authenticated Playwright, and canonical
  Compose acceptance: PASS
- isolated schemas and installed runtime leave zero residue: PASS

## Reconciliation Receipt

The exact-head installed run reconciled two Budget lines and two immutable
Journal consumptions without assuming either count:

| Measure | Amount |
| --- | ---: |
| Approved Budget | 400,000 KRW |
| Reserved | 0 KRW |
| Committed | 0 KRW |
| Posted/Consumed | 165,000 KRW |
| Available | 235,000 KRW |
| P&L direct cost | 165,000 KRW |
| P&L operating result | -165,000 KRW |

The aggregate and per-line authority/watermark hashes are retained in private
evidence. No contact value, credential, database URL, token, or raw prompt is
included in the public Slice record.

## Verification

- exact-head source revision:
  `79fb0a12a9cea7ec5a6c2b27f256fb25c741bd5c`
- canonical release-set digest:
  `sha256:8feaf2cc7bac8ec18b91bd22d30190b66e5282d7c25d8f97d78cc36dd0130480`
- AE product runtime image ID:
  `sha256:b47dffa7c5bea1f96bd597e57309ebd1904e4659c7bb83c0fe4af37266acdd15`
- focused reconciliation regression: `107 passed`
- AE Slice Gate: `7761 passed`, `58 skipped`
- AE coverage: statement `96.30%`, branch `94.13%`
- retained screenshots: `71`, numbered from `001_` through `071_`
- actual PostgreSQL/RustFS/DGX/Playwright/restart/replay: PASS
- zero residue: PASS

## Evidence

- `reports/deployment/mybee-w80-ca00q7a-project-pnl.json`
- `reports/deployment/mybee-w80-ca00q7a-browser-evidence.json`
- `reports/deployment/canonical-platform-oci-image-build.json`
- `reports/deployment/canonical-platform-ae-runtime-image.json`
- `reports/quality/w80-ca00u7-ae-slice-gate.json`
- `reports/mybee/w80-ca00q7a-project-pnl/`

## Productization Decision

The runner obtains the Project, period, Budget rows, Consumption rows,
PostedJournal sources, and P&L projection from the installed product lineage.
Its reconciliation aggregates whatever authoritative line inventory exists.
No scenario-specific product branch, fixture fallback, direct business-table
mutation, route mock, queue, worker, endpoint, or migration was introduced.

`W80-CA00U.7` is CLOSED. `W80-CA00U.8` may proceed with restart, replay, ACK
loss, authority revocation, cross-Tenant, and zero-residue resilience checks.
