# W80-CA00R.6: Protected Dinner and Taxi Acceptance

**Status:** IMPLEMENTED / LIVE ACCEPTANCE PENDING

## Purpose

Close W80-CA00R with one installed, protected acceptance that proves the
requested OA/EOS user identity, browser display-name projection, evidence-aware
Account proposal, immutable VoucherCandidate revision, and PostedJournal
lineage for independent dinner and night-taxi expenses.

## Product Boundary

- The protected live profile now carries `expense_purpose`,
  `settlement_method`, and `evidence_kind` as required typed values.
- `source_kind` remains the spend-execution contract and must equal the
  settlement method in the admitted profile.
- The shared prompt builder passes all typed values without Tenant, Project,
  counterparty, amount, or scenario branches in product code.
- EOS Account policy selects semantic keys; the acceptance resolves the actual
  Candidate Accounts through the admitted Company COA and compares the exact
  latest revision with immutable Journal snapshots.
- The browser verifies the OA-derived `account(display name)` projection.
- Dinner and taxi retain separate proposal, spend, Candidate, approval,
  Journal, interaction, replay, and evidence identities.
- The shared Playwright capture contract uses three-digit sequence numbers.
  The `.6` receipt additionally retains a hash-bound `001..N` canonical screen
  manifest.

## Acceptance Invariants

1. dinner selects `MB-COA-SGA-EMPLOYEE-BENEFIT` / `MB-COA-OTHER-PAYABLES`;
2. taxi selects `MB-COA-SGA-TRAVEL` / `MB-COA-OTHER-PAYABLES`;
3. `MB-COA-ACCOUNTS-PAYABLE-FX` is absent from both admitted KRW cases;
4. the latest Candidate Account IDs, codes, and names match Journal snapshots;
5. requester display name is visible as `account(display name)`;
6. requester correction remains append-only and the latest revision alone is
   submitted and posted;
7. actual OA, AE, WC, and EOS PostgreSQL, installed Playwright, and the remote
   generation provider are used;
8. restart, exact replay, cross-Tenant denial, duplicate prevention, and zero
   residue remain inherited from the protected Q1-Q6 journey;
9. product code contains no live-profile identity or business-value branch;
10. reports contain no credentials, raw prompt, or contact values.

## Implementation

- Extended the protected live-profile schema and admission invariant.
- Promoted one shared expense-scenario builder for dinner and taxi.
- Added policy-derived expected Account selection and Candidate-to-Journal SQL
  evidence checks.
- Added optional requester display-name assertion to the shared installed
  browser matrix without changing legacy/headless defaults.
- Isolated dinner and taxi screen prefixes and promoted three-digit numbering.
- Added `run_mybee_w80_ca00r6_protected_acceptance.py` as a thin acceptance
  wrapper over the existing productized Q6 journey.

## Verification Before Live

- focused Python regression: `130 passed`
- focused protected browser contract: `11 passed`
- canonical AE Web Node regression: `441 passed`;
- AE Slice Gate: `7,646 passed`, `57 skipped`; statement `96.34%`, branch
  `94.27%`;
- contract validation, Golden Journey transition audit, dependency audit, and
  AE coverage-ownership audit: PASS;
- Python static analysis: PASS
- Python and JavaScript syntax checks: PASS

## Installed Project Admission Correction

The first exact-head installed attempt reached the final Project committee
stage but correctly rejected materialization because the protected profile's
Project start date preceded the newly provisioned LegalEntity effective date.
The failure was isolated to the final company-binding transaction; revision
identity and all three WC approval stages remained consistent.

The correction keeps this as a product contract instead of changing a
scenario date implicitly:

- `tenant.legal_entity.effective_from` is now a required protected-profile
  value;
- LegalEntity effectiveness is independent from the current accounting period
  opened by the journey;
- EOS rejects a Project DRAFT or revised DRAFT whose start date precedes the
  bound LegalEntity effective date, before committee approval begins;
- final company-binding validation remains fail-closed as a second authority
  check.

Correction verification:

- profile/Q1 focused regression: `34 passed`;
- EOS Project application regression: `18 passed`, `1 skipped`;
- actual EOS PostgreSQL migration/concurrency smoke: `1 passed` with zero
  residue;
- protected VO00 profile admission with explicit LegalEntity effective date:
  PASS;
- static analysis, syntax, and diff checks: PASS.

The final actual PostgreSQL, remote-provider, headed Playwright, restart/replay,
screen evidence, and zero-residue results will be appended after the protected
live execution.
