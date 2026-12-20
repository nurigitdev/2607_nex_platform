# W80-CA00Y-B.9 PostgreSQL Checkpoint And Installed Readiness

## Status

- Slice: `W80-CA00Y-B.9`
- Status: `IMPLEMENTED_VERIFIED`
- Remote provider required: no
- Database migration required: no
- New process, worker, queue, or image: none

## Protected Boundary

- The checkpoint uses the actual `nex_eos_test`, `nex_oa_test`, and
  `nex_ae_test` databases with their owner-scoped service accounts.
- Each service receives an isolated temporary schema. The runner discovers the
  current migration head from repository inventory, applies the complete
  service migration chain, and removes every temporary schema on completion.
- The matrix reuses the protected Stage-A organization history and Stage-B
  current-authority PostgreSQL tests. It also includes all six organization
  owner-handler/activation/facade regressions from `.2` through `.8`.
- No remote model, fixture-backed authority, direct business-table mutation,
  or production/development database is admitted.

## Query And Readiness Proof

- Runtime database identity is checked against both the URL identity and
  PostgreSQL `current_database()`/`current_user` before tests begin.
- The EOS isolated schema verifies the subject-history, approval-requester,
  proposal-owner, Voucher-Project, and Project-P&L indexes.
- `EXPLAIN (FORMAT JSON)` proves that organization roster, approval authorship,
  and Project P&L reads use their admitted indexes with sequential scans
  disabled for deterministic evidence.
- Business table counts before and after the read matrix are identical.
- Current authorization revocation, historical roster observation, restart,
  replay, cross-Tenant denial, privacy, cursor, and installed release readiness
  remain covered by the protected selector set.

## Verification

- Ruff and `git diff --check`: PASS.
- Focused AE and checkpoint regression: `46 passed`, `1` protected test skipped
  when its explicit environment flag is absent.
- Actual PostgreSQL protected matrix: `135 passed`, `1` non-blocking
  Starlette/httpx deprecation warning.
- Protected selectors: `10`.
- Duration: `28.914` seconds.
- Zero business mutation: PASS.
- Zero temporary-schema residue: PASS.
- Redacted runtime receipt:
  `reports/quality/mybee-w80-ca00yb9-postgres-checkpoint.json`.

The reproducible entrypoint is
`scripts/quality/run_mybee_w80_ca00yb9_postgres_checkpoint.py`. It fails closed
when a required database URL is absent or its admitted account/database
identity drifts. The receipt contains database and user names only; it excludes
URLs, passwords, and other secrets.

## Handoff

`W80-CA00Y-B.10` may now run the installed natural-language and Playwright
acceptance against the live generation provider. It must reuse the admitted
registry/lock set, number screenshots from `001_`, verify menu/API/IA
convergence, and finish with the Repository Full Gate and Stage-B As-Built
freeze.
