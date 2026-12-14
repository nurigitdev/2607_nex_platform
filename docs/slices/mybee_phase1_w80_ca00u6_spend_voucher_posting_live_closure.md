# W80-CA00U.6 Spend, Evidence, Voucher, and Posting Installed Closure

## Status

- State: CLOSED
- Date: 2026-12-15
- Database migration: none
- New table or queue: none
- Corrective prerequisite: `W80-CA00U.6A`
- Next Slice: `W80-CA00U.7`

## Scope

This parent Slice closes `TEST_MYBEE_005` and `TEST_MYBEE_006` through the
installed product path. Dinner and night-taxi expenses remain independent
business lineages while using the same generic SpendExecution, evidence,
VoucherCandidate, accounting approval, NSL WRITE, and immutable Journal
contracts.

## Acceptance Matrix

- finally approved BusinessProposal precedes each SpendExecution: PASS
- evidence reaches `EVIDENCE_READY` before Voucher creation: PASS
- requester review and explicit accounting submission: PASS
- accounting rejection preserves the rejected revision and reason: PASS
- corrected evidence creates an append-only latest Candidate revision: PASS
- only the latest revision is resubmitted and approved: PASS
- single eligible `finance_approver` direct assignment and fresh OA SoD: PASS
- multi-eligible `finance_approver` atomic role-pool claim, competing-claim
  denial, replay, restart, and revocation: PASS in the actual PostgreSQL
  `W80-CA00Q.5B` protected gate
- EOS resolves Project, Account, currency, date, and current Budget authority:
  PASS
- every EXPENSE debit line carries a deterministic Budget Commitment: PASS
- non-expense credit lines cannot carry a Budget Commitment: PASS
- historical Candidate-to-Commitment bindings remain readable: PASS
- only the latest approved Candidate revision creates a Budget Consumption:
  PASS
- Budget Consumption amount, currency, commitment, Candidate revision, and
  Journal identity match: PASS
- one immutable PostedJournal per admitted posting identity: PASS
- PA result finalization and IA Workspace publication: PASS
- dinner and taxi Candidate, SpendExecution, replay key, semantic hash,
  Commitment, Consumption, Journal ID, and Journal number remain distinct:
  PASS
- restart and exact replay create no duplicate Candidate, Commitment,
  Consumption, Journal, or result: PASS
- actual PostgreSQL, RustFS, OpenBao, signed trust, workers, and authenticated
  Playwright: PASS
- isolated schema, container, queue, wait, object, and business residue:
  `zero_residue=true`

The installed journey used one active accounting authority and therefore
exercised the product's direct-assignment branch. The role-pool branch is not
fabricated by temporarily changing the business profile; its concurrency and
ownership semantics remain covered by the dedicated product PostgreSQL gate.

## Verification

- exact-head source revision:
  `7e6a9de7a5dcf9e0ffb1c441cfd0ed200c06843e`
- canonical release-set digest:
  `sha256:fd0e66331a3a0f5fb2fda92f1dc2249e6322db1e3f4ea2652e79cb11acb437d3`
- AE product runtime image ID:
  `sha256:692f02ec02c00c24278830b5ecbda2ccacbe4cb43ef0455bd4750b3ee7bd3f65`
- retained screenshots: `67`
- focused Q5/Q6 acceptance projection regression: `79 passed`
- EOS Slice Gate: `3274 passed`, `89 skipped`
- EOS coverage: statement `96.63%`, branch `94.36%`
- AE Slice Gate: `7759 passed`, `58 skipped`
- AE coverage: statement `96.30%`, branch `94.13%`
- contract, transition, product-dependency, and ownership audits: PASS

## Evidence

- `reports/deployment/mybee-w80-ca00q6-taxi-voucher.json`
- `reports/deployment/mybee-w80-ca00q6-browser-evidence.json`
- `reports/mybee/w80-ca00q6-taxi-voucher/`
- `reports/deployment/canonical-platform-oci-image-build.json`
- `reports/deployment/canonical-platform-ae-runtime-image.json`
- `docs/slices/mybee_phase1_w80_ca00u6a_spend_budget_commitment_voucher_lineage.md`
- `docs/slices/mybee_phase1_w80_ca00q5b_accounting_approval_claim.md`

## Productization Decision

No Tenant, Project, Account, amount, ratio, principal, Candidate, Commitment,
or Journal identity is embedded in product code. The profile supplies protected
inputs only. All mutation uses Web or protected product APIs; SQL is read-only
evidence. No route mock, direct business-table mutation, scenario queue,
fixture fallback, migration, or new worker was added.

`W80-CA00U.6` is CLOSED. `W80-CA00U.7` may proceed with Budget, actual,
Journal, and Project P&L reconciliation.
