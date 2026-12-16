# W80-CA00W-A.5 Protected PostgreSQL Gate And Stage-B Entry Decision

**Status:** CLOSED

**Date:** 2026-12-16

## Scope

This Slice closes the Stage A temporal-authority foundation on actual
`nex_eos_test` and `nex_oa_test`. It adds no product process, queue, API, NSL,
or database migration. Test data is created through product repositories in
disposable migrated schemas; direct SQL is limited to database identity,
immutability-trigger, and zero-residue evidence.

## Protected Matrix

- Canonical EOS migration head `2577_eos_project_membership_history` and OA
  head `2560_oa_administrative_session_authority`.
- EOS add, role change, removal, and reactivation as immutable source versions
  `1..4`.
- OA complete snapshot admission, exact ACK-loss replay, concurrent replay,
  stale-version rejection, and restart reconstruction.
- Historical Project and P&L read allow with current read authority.
- P&L receipt binding to `project-pnl-privacy.v1` without amount disclosure.
- Out-of-interval, historical WRITE, current-scope revocation, current
  membership suspension, and cross-Tenant denial.
- DB-level EOS history `UPDATE` rejection and unchanged four-event history.
- Random EOS/OA acceptance schemas removed and verified absent after each run.

## Verification

- Protected actual PostgreSQL Gate: `1 passed`.
- Stage A focused matrix with actual PostgreSQL: `79 passed`.
- OA Slice Gate: `1433 passed, 15 skipped`; statement `96.52%`, branch
  `94.83%`.
- EOS Slice Gate retained from W80-CA00W-A.2: `3283 passed, 89 skipped`;
  statement `96.72%`, branch `94.47%`.
- Static formatting and checks: passed.

## Decision

`W80-CA00W-A` is closed and `W80-CA00W-B` entry is approved. Stage B may add
owner-service temporal Project/Project-P&L queries and then NSL/IA activation.
It must consume this Stage A evidence contract and must not create a parallel
membership history, browser-side authority filter, model-selected subject, or
NSL-local authorization rule.
