# W80-CA00L.2 Business Identifier Profile and Atomic Counter Foundation

## Status

IMPLEMENTED / ACTUAL POSTGRESQL SMOKE PASSED / TWO-LANE CHECKPOINT PASSED

## Product Boundary

- Frozen the user-facing format as `TTTT-EEEE-KK-YYYY-NNNNNN`, where the
  tenant and LegalEntity codes are explicit four-character profiles rather
  than arbitrary slices of internal identifiers.
- Admitted `BP`, `SE`, `VC`, and `JE` as the markers for BusinessProposal,
  SpendExecution, VoucherCandidate, and PostedJournal respectively.
- BusinessProposal, SpendExecution, and VoucherCandidate counters use the
  LegalEntity calendar year in its configured business timezone. PostedJournal
  uses the explicitly admitted fiscal year.
- Counters are independent per tenant, LegalEntity, number kind, and year,
  start at `000001`, and fail closed after `999999`.
- Exact replay uses `issuance_key` plus `semantic_hash`; a semantic mismatch
  never advances the counter and returns a typed conflict.
- Historical numbers are not backfilled or mutated by this Slice. Prospective
  aggregate integration belongs to W80-CA00L.3 through `.6`.

## Implementation

- Added `business_numbers.py` with immutable profile registration, transaction-
  participating issue APIs, deterministic formatting, typed failure contracts,
  timezone/fiscal-year selection, and replay-safe projections.
- Added short owner-scoped tables:
  - `eos_number_tenant`
  - `eos_number_entity`
  - `eos_number_counter`
  - `eos_number_issue`
- Added migration `2555_eos_business_number_foundation.sql` with profile and
  issue immutability triggers plus counter delete protection.
- The number service can join an existing EOS transaction through
  `issue_in_session()`, allowing later proposal, voucher, and Posting writes to
  commit or roll back atomically with their business number.
- Kept the existing PostedJournal display number behavior unchanged in this
  foundation Slice. W80-CA00L.6 will perform the prospective cutover.
- Reconciled the W80-CA00J.3 migration test so it verifies its own append-only
  migration admission instead of incorrectly requiring `2554` to remain the
  repository head forever.

## Verification

- Focused unit and contract tests: `26 passed`.
- New business-number module coverage: statement `100%`, branch `100%`.
- Actual `nex_eos_test` PostgreSQL protected smoke: `1 passed`.
  - verified `nex_eos_test` / `nex_eos_user` identity;
  - applied migration `2555` in an isolated schema;
  - issued 12 concurrent VoucherCandidate numbers exactly once as serials
    `000001` through `000012`;
  - proved exact replay does not advance the counter;
  - proved the issued-number ledger rejects mutation;
  - dropped the isolated schema for zero residue.
- NeX-EOS Slice Gate: `2587 passed`, `71 skipped`.
- NeX-EOS statement coverage: `96.50%` (`95.00%` threshold).
- NeX-EOS branch coverage: `94.42%` (`94.00%` threshold).
- Contract validation, Golden Journey transition audit, and demo/product
  dependency audit: passed.
- Two-lane Checkpoint Gate: passed.
  - run id: `checkpoint-20261130t095517z-4456ea2e`;
  - admitted `max_parallel`: `2`;
  - all nine owner lanes passed in `1393.001s`;
  - serial cross-service integration passed in `205.195s`;
  - serial repository regression passed with `2160 passed`, `19 skipped` in
    `638.856s`;
  - final summary: `parallel_checkpoint_gate=pass`, owner tests `1773`, total
    duration `2270.61s`.

W80-CA00L.3 may now issue a proposal number in the same transaction that
admits a Project-scoped BusinessProposal. It must not duplicate the counter or
derive display codes from UUID text.
