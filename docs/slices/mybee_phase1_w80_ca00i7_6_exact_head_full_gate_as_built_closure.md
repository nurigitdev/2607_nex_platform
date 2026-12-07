# W80-CA00I.7.6 Exact-Head Full Gate and As-Built Closure

## Status

IMPLEMENTED / EXACT-HEAD FULL GATE PENDING

## Decision

W80-CA00I.7.5D admitted the `ca00i7` profile on exact revision `3726cdce`
with identical inventory, JUnit, and coverage evidence and a `16.0187%`
wall-time reduction. This Slice promotes that admitted profile to the canonical
Full Gate default and executes the unchanged release tail on one immutable
implementation revision.

## Canonical Promotion

```text
scripts/quality/run_quality_gate.sh default profile=ca00i7
run_parallel_quality_gate.execute_parallel_full_test_phase default=ca00i7
run_parallel_quality_gate.py full-test-phase CLI default=ca00i7
```

The following rollback paths remain available:

```text
NEX_QUALITY_GATE_FULL_PROFILE=ca00i6
run_parallel_quality_gate.py full-test-phase --full-profile ca00i6
NEX_QUALITY_GATE_EXECUTION=serial
```

The promotion does not change test ownership, inventory, thresholds, database
identity, maximum pytest concurrency, protected ordering, product runtime, or
database schemas.

## Focused Verification

- Python API and CLI select `ca00i7` by default.
- The canonical shell wrapper selects `ca00i7` by default.
- Explicit `ca00i6` execution remains covered as the immediate rollback.
- The manifest remains source-digest current with zero missing or duplicate
  assignments.

Focused result:

```text
parallel/tiered quality-gate contracts = 76 passed
full inventory test files              = 1931
resolved missing assignments           = 0
resolved duplicate assignments         = 0
shell syntax / Python compilation       = PASS
```

## Exact-Head Closure Procedure

1. commit the canonical promotion and focused contracts;
2. run `scripts/quality/run_quality_gate.sh` without selectors or profile
   overrides on that immutable revision;
3. require the complete pytest/coverage phase, thresholds, contract audits,
   smoke matrix, protected PostgreSQL checks, deployment checks, and release
   tail to pass;
4. record revision, inventory, JUnit, coverage, timing, database identity,
   rollback, and zero-residue evidence;
5. mark W80-CA00I.7 and its parent amendment complete only after exit `0`.

## Stop Conditions

- The canonical wrapper does not select `ca00i7` without an override.
- Inventory, JUnit, or coverage differs without an admitted source change.
- Statement coverage falls below `96%` or branch coverage below `94%`.
- More than two active pytest processes are observed.
- A protected or release-tail command fails.
- Development databases are used as disposable test targets.
- Either `ca00i6` or serial rollback is no longer runnable.

## Result

Pending exact-head canonical Full Gate evidence.
