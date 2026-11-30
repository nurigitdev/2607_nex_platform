# W80-CA00L.8 Protected PostgreSQL, Playwright, and Full Gate Closure

**Status:** COMPLETE / EXACT-HEAD PROTECTED ACCEPTANCE PASSED

**Completed:** 2026-12-01
**Parent:** W80-CA00L

## Closed Boundary

- The complete Project expense lineage remains authoritative in EOS:
  Project-scoped proposal, approved envelope, spend execution, private
  evidence metadata, VoucherCandidate, immutable PostedJournal, and Project
  P&L projection.
- `proposal_no`, `spend_execution_no`, `voucher_no`, and `journal_no` are the
  user-facing lineage. Internal UUIDs remain opaque foreign keys.
- Operational approval/execution measures and accounting actuals are projected
  separately through the owner-scoped AE facade.
- Existing EOS, OA, WC, and AE storage is reused. This closure Slice added no
  table, queue, migration, or alternate source of truth.
- Remote generation, embedding, and reranking providers were not required for
  this deterministic domain closure.

## Actual PostgreSQL Evidence

Protected tests used the actual local test databases and isolated schemas where
the smoke contract required them:

- EOS W80-CA00L.2-.7 combined journey: `6 passed` in `24.42s` against
  `nex_eos_test`.
  - atomic business-number issuance, Project-scoped proposal, partial spend
    execution, evidence, voucher binding, Posting, replay, and lineage query
    passed;
  - isolated schemas and Slice-owned data were removed after execution.
- AE review/resume/ACK-loss journey: `2 passed` in `10.92s` against
  `nex_ae_test`.
- EOS/OA Project-entitlement lifecycle: `1 passed`, `15 deselected` in
  `5.82s` against `nex_eos_test` and `nex_oa_test`.
- WC/OA fail-closed authorization: `3 passed` in `1.13s` against
  `nex_wc_test` and `nex_oa_test`.

The WC authorization smoke had encoded migration `1003` as the current head.
The closure retained `1003_wc_work_item_authorization` as a required historical
boundary while deriving the current head from the migration inventory. This is
a test-harness baseline reconciliation, not a product-schema change.

## Authenticated Playwright Evidence

The W80-CA00L.8 Chromium acceptance passed `11/11` checks and wrote two
owner-private screenshots under `reports/mybee/w80-ca00l8-playwright/`:

1. `01-project-expense-lineage.png`
2. `02-business-number-search.png`

It proves authenticated AE-facade-only browser traffic, owner Project lookup,
Project Code-first display, UUID opacity, exact business-number search,
separate operational and accounting measures, and the complete four-number
lineage. The screenshots contain bounded synthetic acceptance data and no
private payload.

## Exact-Head Repository Full Gate

The final run used the admitted two-lane profile:

```text
NEX_QUALITY_GATE_EXECUTION=parallel
NEX_QUALITY_GATE_MAX_PARALLEL=2
NEX_QUALITY_GATE_RUN_ID=w80-ca00l8-closure-rerun
```

Results:

- Parallel Full Gate phase: `1,899` test files in `3203.882s`.
- Combined JUnit: `24,830` tests, `0` failures, `0` errors, `206` skipped.
- AE owner lane: `6,674 passed`, `44 skipped`.
- Serial integration: `1,147 passed`, `23 skipped`.
- Serial repository regression: `2,849 passed`, `20 skipped`.
- Repository statement coverage: `96.13%` against the `96.00%` threshold.
- Repository branch coverage: `94.94%` against the `94.00%` threshold.
- Product statement/branch coverage: `98.08%` / `96.48%`.
- Smoke/test-harness statement/branch coverage: `93.59%` / `91.64%`.
- Contract validation: `281` schemas, `322` examples, `260` negative
  examples, and `10` OpenAPI documents.
- Web Node regression: `416/416` passed.
- Web React regression: `196/196` passed; typecheck and production build
  passed.
- Full Web acceptance: `6` journeys, `71` checks, and `16` screenshots.

The first exact-head run correctly rejected the stale MyBee platform lock after
the additive EOS expense-lineage OpenAPI change. Only the canonical EOS digest
was regenerated, focused lock tests passed, and the complete two-lane Full Gate
was rerun from the beginning. No threshold was changed.

Existing non-blocking Starlette/httpx deprecation and frontend bundle/module
warnings remain unchanged. No new blocking warning was introduced.

## Acceptance Reconciliation

| Requirement | Evidence |
| --- | --- |
| Project-scoped authority | EOS proposal and Project-entitlement PostgreSQL journeys |
| Allowance and partial execution | EOS combined protected journey |
| Evidence and voucher lineage | EOS combined journey and four-number projection |
| Accounting SoD | WC/OA fail-closed authorization and AE resume tests |
| Immutable Posting and replay | EOS Posting/replay tests and Full Gate |
| User-facing identity | Chromium Project Code and business-number checks |
| UUID opacity | Browser assertion and AE projection contract |
| P&L semantic separation | Operational/accounting projection checks |
| Restart and ACK loss | AE review/resume/ACK-loss PostgreSQL journey |
| Zero residue | Isolated-schema cleanup and exact-head regression |
| Coverage preservation | Statement `96.13%`, branch `94.94%` |

## Handoff

W80-CA00L is closed. Future procurement, treasury, payroll, warehouse, or
accounts-payable work must extend this lineage through separately admitted
domain contracts and must not overload SpendExecution, VoucherCandidate, or
PostedJournal with a second authority meaning.
