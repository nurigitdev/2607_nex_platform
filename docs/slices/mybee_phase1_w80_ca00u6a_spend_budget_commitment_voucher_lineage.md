# W80-CA00U.6A Spend-to-Budget Commitment and Voucher Lineage Closure

## Status

- State: IMPLEMENTED; installed acceptance pending exact-head OCI rebuild
- Date: 2026-12-14
- Database migration: none
- New table or queue: none
- Parent resume boundary: `W80-CA00U.6`

## Objective

Close the product gap between an approved Project Budget, an explicit
`SpendExecution`, and the expense lines of the resulting VoucherCandidate.
EOS, rather than the browser or a scenario harness, selects the current Budget
authority and preserves the selected commitment through Voucher review,
correction, accounting approval, and Posting lineage.

## Product Contract

1. EOS resolves one ACTIVE annual Budget Book for the Voucher company and
   recognition date. A Project outside that Book, a `CHILD_ONLY` Mother direct
   posting, or an ambiguous latest Account Budget/Project binding fails closed.
2. Only debit lines whose admitted account category is `EXPENSE` require a
   Budget Commitment. The total bound expense debit must be authorized by the
   exact `EVIDENCE_READY` SpendExecution, Project allocation, currency, and
   amount.
3. Commitment identity is deterministic from Tenant, Candidate, revision, and
   line source identity. Reserve and commit occur in the same EOS transaction
   as Candidate persistence.
4. The generated `budget_commitment_id` is preserved in the MyBee
   VoucherCandidate client and BusinessVoucher projection. The browser may
   display it but cannot select Budget authority.
5. An unchanged correction revision reuses the exact committed authority.
   Account, amount, or recognition-date changes release the old commitment and
   bind the latest revision to a new commitment in one transaction. Historical
   rows remain immutable as `RELEASED` evidence.
6. Insufficient Budget, stale Spend authority, cross-Tenant access, unknown
   account, missing binding, replay conflict, or incomplete line binding rolls
   back the whole mutation.

## Implementation

- `EosBudgetCommitmentService.bind_spend_expense_lines_in_session()` owns the
  generic authority resolution and deterministic line binding.
- `EosCreateVoucherCandidateService` invokes the binder before revision 1 is
  stored.
- `EosBusinessVoucherDraftService` invokes the same binder for correction
  revisions and projects `budget_commitment_id` to the protected facade.
- Canonical dependency composition injects the existing Budget Commitment
  service into both product paths.
- MyBee and AE Web contracts carry the optional identifier without allowing
  browser-authored authority selection.
- Existing Budget Book, Account Budget, Project Budget Binding, Budget
  Commitment, SpendExecution, and VoucherCandidate tables are reused.

## Verification

- focused W80-CA00U.6A regression: `17 passed`
- VoucherCandidate/BusinessVoucher/facade regression: `161 passed`, `7 skipped`
- MyBee VoucherCandidate consumer and lineage regression: `96 passed`
- AE Web React contract: `5 passed`
- AE Web TypeScript v2 typecheck: PASS
- actual `nex_eos_test` PostgreSQL migration/rebind/restart/replay smoke: PASS
- PostgreSQL isolated-schema cleanup: PASS, zero residue
- EOS Slice Gate: `3274 passed`, `89 skipped`
- EOS statement coverage: `96.63%` (threshold `95.00%`)
- EOS branch coverage: `94.36%` before final version-history branch addition
- contract, Golden Journey transition, product-dependency, and tiered gate
  audits: PASS

## Installed Acceptance

The first installed re-run correctly reached Spend evidence review but used the
previous canonical EOS image and reproduced the original fail-closed error:
`Active Budget Book requires an exact commitment per EXPENSE line`. The runner
returned `zero_residue=true`. Exact-head nine-image OCI rebuild and the parent
`W80-CA00U.6` PostgreSQL/RustFS/Playwright replay are required before this
Slice can be marked CLOSED.

## Productization Guard

No Tenant, Project, account, amount, ratio, Candidate, or commitment identity
is embedded in product code. Test setup creates authoritative input records;
the production decision is made only by the generic EOS resolver. No direct
business-state mutation, fixture fallback, migration, new queue, or new table
was added.
