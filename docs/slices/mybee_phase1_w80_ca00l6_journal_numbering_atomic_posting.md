# W80-CA00L.6 Journal Numbering and Atomic Posting Integration

**Status:** COMPLETE

**Completed:** 2026-11-30

## Scope

This Slice replaces prospective collision-prone Journal display identities
with the admitted W80-CA00L business-number profile and settles the complete
SpendExecution-to-PostedJournal lineage inside the existing EOS Posting
transaction.

## Decisions

- `eos_journal_sequence` remains the period-scoped internal ledger ordering
  authority. It is not reused as the external business-number counter.
- Prospective installed Posting issues `POSTED_JOURNAL` identity through the
  atomic W80-CA00L.2 counter using fiscal-year semantics.
- Historical/compatibility Posting keeps the legacy formatter only when the
  explicit `LEGACY_COMPATIBILITY` policy is selected.
- The installed composition uses `SPEND_BOUND_NUMBERED` and fails closed when
  VoucherCandidate SpendExecution lineage or the number service is absent.
- One SpendExecution can be represented by multiple bounded VoucherCandidates.
  Therefore the execution remains `VOUCHER_LINKED` after a partial Posting and
  becomes `POSTED` only when the sum of Posted candidate bindings equals the
  immutable execution amount.
- No single `posted_journal_id` was added to SpendExecution because that would
  be incorrect for the admitted one-execution-to-many-voucher boundary. The
  authoritative path is execution -> candidate -> PostedJournal.
- Journal stage, approved-document consumption, candidate CAS, execution
  settlement, idempotency receipt, and outbox result remain one EOS database
  transaction.

## Implementation

- `EosJournalPostingService` now admits explicit Posting write policy and an
  `EosBusinessNumberService` dependency.
- Journal-number issuance is semantic-hash-bound to tenant, company,
  candidate/revision/hash, and fiscal year.
- Strict settlement revalidates linked execution state, company, envelope,
  and immutable semantic hash before calculating Posted amount.
- Result projection additively exposes `spend_execution_id` and
  `spend_execution_state` for new product writes; legacy results omit them.
- Installed EOS dependency composition selects the strict policy.
- Contract examples now show `VO00-NVT0-JE-2026-000001` and the optional
  SpendExecution result lineage.

## Verification

- Focused W80-CA00L.6 tests: `6 passed`.
- Atomic Posting and canonical-contract regression: `23 passed, 1 skipped`.
- Actual `nex_eos_test` PostgreSQL protected smoke: `1 passed`.
  - migrations through `2558` were admitted in an isolated schema;
  - strict VoucherCandidate Posting issued one canonical Journal number;
  - exact replay returned the same Journal and SpendExecution result;
  - SpendExecution reached `POSTED` in the same commit;
  - the isolated schema was removed after the run.
- EOS Slice Gate: `2650 passed, 75 skipped`.
  - statement coverage: `96.41%`;
  - branch coverage: `94.28%`, equal to the W80-CA00L.5 baseline.
- Contract validation: `schemas=280`, `examples=322`,
  `negative_examples=260`, `openapi=10`.
- Ruff and `git diff --check` passed for changed source and test files.

## Handoff

W80-CA00L.7 may now project approval authority, remaining allowance,
executed-unposted value, Posted actual, and management allocation separately,
and expose the four business-number identities without making UUIDs the normal
user-facing key.
