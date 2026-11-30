# W80-CA00L.5 Voucher Number and Execution Binding

**Status:** COMPLETE

**Completed:** 2026-11-30
**Parent:** W80-CA00L

## Scope

This Slice binds each prospective VoucherCandidate to one admitted
SpendExecution and its immutable evidence set. It also issues the first
user-facing `voucher_no` while preserving historical v2/UUID-only records as a
readable compatibility baseline.

## Decisions

- Prospective installed writes use the `SPEND_BOUND_NUMBERED` policy.
- A binding is all-or-none: execution ID, execution semantic hash, positive
  bound amount, and evidence-set hash are required together.
- The bound execution must match tenant, company, approved envelope, currency,
  immutable approved-document payload hash, and Project allocation.
- Candidate debit amount and Project allocation are conserved under a locked
  execution. Concurrent over-binding fails closed.
- Every candidate line references evidence admitted to the same execution.
- `voucher_no` is issued once through the W80-CA00L.2 business-number service
  and remains stable across correction revisions.
- Correction revisions may change accounting presentation but cannot change
  execution amount, execution identity, or evidence identity.
- Existing v2 commands and legacy candidate rows remain readable. The
  compatibility repository may read/replay them but the installed product
  composition does not use it for new writes.

## Implementation

- Migration `2558_eos_voucher_execution_binding` adds nullable compatibility
  columns to `eos_voucher_candidate`, a short-named FK/index/unique constraint,
  and an immutable binding trigger.
- The installed EOS dependency graph constructs the business-number service
  before the strict VoucherCandidate repository.
- `eos_voucher_candidate_create.v3` carries the complete SpendExecution
  binding while retaining the stable operation identity and v2 parser.
- Business-voucher draft creation derives the bound amount from balanced debit
  lines and rejects partial binding input.
- EOS and AE OpenAPI descriptions, product capability admission, NSL bundle
  manifests, and immutable locks were rebound to the admitted contracts.

## Verification

- Focused W80-CA00L.5 tests: `11 passed`.
- Voucher, business-voucher, AE facade, and compatibility regression:
  `133 passed, 7 skipped`.
- W70 registry, bundle, and admission regression: `169 passed`.
- Actual `nex_eos_test` PostgreSQL protected smoke: `1 passed`.
  - migrations through `2558` were applied in an isolated schema;
  - two concurrent `6000` bindings against a `10000` execution admitted only
    one winner;
  - the losing transaction failed with amount-exceeded semantics;
  - business-number identity and database immutability trigger were verified;
  - the isolated schema was removed after the run.
- EOS Slice Gate: `2643 passed, 74 skipped`.
  - statement coverage: `96.41%`;
  - branch coverage: `94.28%`;
  - the prior W80-CA00L.4 branch baseline of `94.27%` was preserved and
    slightly increased.
- Contract validation: `schemas=280`, `examples=322`,
  `negative_examples=260`, `openapi=10`.
- Ruff, YAML parsing, compatibility lock, generated registry/bundle check
  modes, and `git diff --check` passed.

## Checkpoint

The W80-CA00L Checkpoint is not repeated in this Slice. The latest Checkpoint
after W80-CA00L.4 passed with exactly two lanes. The next Checkpoint execution
must also use exactly two lanes, as required by the parent work order.

## Handoff

W80-CA00L.6 may now issue collision-safe Journal numbers inside the existing
atomic Posting transaction and finalize SpendExecution, VoucherCandidate,
approved-document consumption, PostedJournal, and outbox lineage together.
