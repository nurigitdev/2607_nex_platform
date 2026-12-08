# W80-CA00Q.5A Accounting Rejection Evidence Amendment

## Objective

Close the product gap between an accounting rejection and a corrected voucher
resubmission. A receipt added after rejection must belong to a new immutable
VoucherCandidate revision, while the rejected revision, decision, and evidence
set remain reproducible.

## Product Boundary

- Correction evidence is admitted only while the VoucherCandidate is
  `RETURNED_FOR_CORRECTION` and its SpendExecution remains `VOUCHER_LINKED`.
- The existing SpendExecution evidence store and VoucherCandidate revision
  store remain authoritative. No queue or table was added.
- Evidence insertion, SpendExecution version advancement, and Candidate
  revision append occur in the same EOS business transaction.
- Each new Candidate revision stores an immutable evidence-set hash and the
  ordered evidence identity/hash snapshot used by that revision.
- Historical revisions and rejection events are never updated. Only the latest
  Candidate revision may be explicitly resubmitted and later posted.
- The existing header-level `evidence_set_hash` remains available for legacy
  rows. A historical revision without snapshot fields uses that binding only as
  a compatibility fallback; malformed or drifted bindings fail closed.
- Tenant, owner, execution, evidence identity, content digest, set hash, and
  replay semantics are validated by product services. No TEST_MYBEE, Tenant,
  Project, account, amount, or receipt fixture entered runtime code.

## Persistence And Runtime Changes

Migration `2565_eos_voucher_revision_evidence_snapshot` extends
`eos_voucher_candidate_revision` with nullable `evidence_set_hash` and
`evidence_snapshot` columns plus a paired-presence constraint. The migration
does not backfill or mutate immutable historical revisions and creates no new
table.

`SpendExecutionRepository` now resolves and appends correction evidence in an
existing transaction with owner scope, semantic digest validation, optimistic
version control, and exact replay. `VoucherCandidateRepository` records and
selects revision-scoped evidence snapshots. Business voucher revision and
accounting display projections consume only the selected revision evidence and
reject missing, duplicate, tampered, or set-drifted evidence.

The AE Web voucher correction surface uses the existing private attachment
upload flow. It uploads and locks the selected correction receipt first, then
sends its typed evidence reference with the explicit revision command. The
upload control is available only in the correction state.

## Verification

- Q5A focused EOS tests: `17 passed`
- SpendExecution plus Q5A focused regression: `54 passed`
- NeX-EOS Slice Gate: `2897 passed`, `80 skipped`, commands `6/6`
- EOS statement coverage: `96.80%` against baseline `96.78922040423484%`
- EOS branch coverage: `94.91%` against baseline `94.88977955911824%`
- contract validation: 283 schemas, 323 examples, 261 negative examples,
  and 10 OpenAPI documents
- Golden transition and demo-product dependency audits: PASS
- AE Web focused tests: `10 passed`
- AE Web TypeScript and production build: PASS
- actual `nex_eos_test` PostgreSQL isolated-schema migration/state smoke: PASS
  at migration head `2565_eos_voucher_revision_evidence_snapshot`; both new
  columns and the no-new-table boundary were verified and the schema was
  removed afterward
- `git diff --check`: PASS

Coverage evidence is stored in
`reports/quality/w80-ca00q5a-nex-eos.coverage.json`. The existing non-blocking
Starlette/httpx deprecation and frontend bundle-size/module-directive warnings
remain unchanged.

## Status

CLOSED on 2026-12-08. Parent Slice `W80-CA00Q.5` may resume the installed
dinner-voucher rejection, corrected receipt, resubmission, approval, NSL WRITE,
and immutable Journal posting journey without carrying a mutable evidence or
revision-binding exception.
