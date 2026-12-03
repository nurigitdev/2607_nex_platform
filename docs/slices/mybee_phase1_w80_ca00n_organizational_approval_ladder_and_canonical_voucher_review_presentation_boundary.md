# W80-CA00N As-Built: Organizational Approval Ladder and Canonical Voucher Review

**Status:** COMPLETE

**Date:** 2026-12-03

**Database migration:** None

## Scope Closed

1. EOS derives a requester-relative `PART_LEAD -> TEAM_LEAD -> GROUP_LEAD -> CEO`
   route from the active amount/risk policy and fresh OA authority. The
   requester level and lower levels are removed, absent upper authority fails
   closed, and self approval is not synthesized.
2. Proposal review uses a stable field order, shared Korean date-only policy
   (`YYYY/MM/DD` display with ISO wire value), and non-repeating money hints.
3. Approval and voucher-edit views use the same canonical accounting semantics:
   one document currency, ordered account name/code lines, and explicit debit
   and credit totals. Workspace remains a truthful summary when authoritative
   line detail is not present in its existing result contract; it does not
   invent accounting lines.
4. Accounting rejection can append an account-only Candidate revision through
   `FINANCE.VOUCHER_CANDIDATE.CORRECT_ACCOUNTS`. Amount, Project, currency,
   evidence, line order, and source lineage remain immutable. The exact
   rejecting actor and return receipt are required and requester resubmission
   is explicit.
5. Approval UI no longer renders raw JSON as the default business summary.
   Accounting detail is projected as a typed voucher document and unavailable
   authority is represented by a bounded diagnostic code.

## Product Boundaries

- EOS remains the organization, account, approval-policy, Candidate revision,
  and accounting state authority.
- WC remains the immutable human-decision authority.
- AE derives browser identity server-side, binds exact WC/EOS references, and
  exposes only owner-scoped projections.
- AE Web provides presentation and account selection only. It does not infer
  authority, alter amounts, or reconstruct missing accounting data.
- International terminology localization remains deferred; wire identities are
  language-neutral.

## Verification

### Focused and Regression

- EOS account-correction focused coverage: 24 passed; module statement 100%,
  branch 100%.
- EOS Slice Gate: 2,719 passed, 78 protected skips; total statement 96.30%,
  branch 94.08%; account-correction scope 100%/100%.
- AE facade/projection focused regression: 85 passed.
- AE Slice Gate: 7,325 passed, 57 protected skips; total statement 96.43%,
  branch 94.56%; approval-facade scope statement 97.60%, branch 98.15%.
- Frontend focused Vitest: 24 passed.
- TypeScript `typecheck:v2`: passed.
- Vite production build: passed with the pre-existing bundle-size/module
  directive warnings only.

### Actual PostgreSQL

The protected smoke admitted actual `nex_ae_test`, `nex_wc_test`,
`nex_oa_test`, and `nex_eos_test` identities, applied each service's latest
migration inventory in an isolated schema, and cleaned all schemas afterward.
It then proved EOS account-only correction, restart-safe replay, exact revision
identity, immutable debit amount, immutable evidence hash, and no duplicate
revision. Result: 1 passed.

### Authenticated Playwright

The protected browser acceptance passed 12 checks and captured three screens:

- `reports/mybee/w80-ca00n6/01-canonical-voucher-review-desktop.png`
- `reports/mybee/w80-ca00n6/02-account-correction-result-desktop.png`
- `reports/mybee/w80-ca00n6/03-account-correction-result-mobile.png`

The evidence proves authenticated routing, canonical voucher line/totals
presentation, raw JSON exclusion, account-only correction interaction, and
desktop/mobile overflow safety.

### Repository Full Gate

The exact-head Full Gate completed with `exit 0` under run
`full-20261203t043003z-3818a554`:

- all nine owner lanes passed with `max_parallel=2`;
- serial cross-service integration passed across 154 test files;
- serial repository regression completed with 2,857 passed and 20 protected
  skips;
- statement coverage was 96.01% against the 96.00% threshold;
- branch coverage was 94.79% against the 94.00% threshold;
- product-code coverage remained 98.11% statement and 96.50% branch;
- Full Web Acceptance v2 passed six journeys, 71 checks, and 16 screenshots.

The first exact-head attempt exposed an obsolete Playwright fixture assumption:
the browser no longer requests scopes directly, while six historical UXM
fixtures copied the absent `requested_scopes` value into the OA response. The
fixtures now model server-issued `workspace:use` authority when the browser
omits scope selection. The focused fixture contract and Full Web Acceptance
were rerun before the final Full Gate.

## Deferred

- Korean/English/Japanese/Chinese/Vietnamese terminology localization.
- Mixed-currency accounting-line presentation; current admitted vouchers are
  single-currency documents.
- Workspace line-detail expansion requires a separately versioned authoritative
  result contract and was not fabricated in this amendment.
