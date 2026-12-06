# W80-CA00I.7.3 Mixed Two-Process Work-Conserving Scheduler

## Status

COMPLETE

## Scope

- apply mixed scheduling only to the Repository Full pytest/coverage phase;
- start AE first and repository-concurrent second;
- retain an exact maximum of two active pytest workers;
- keep serial integration and repository-protected work outside the mixed phase.

## Implementation

`execute_mixed_full_lanes()` now consumes the reconciled Full inventory. It:

1. rejects every parallel budget other than `2`;
2. starts `nex-ae-api` and waits for its start signal;
3. starts `repository-concurrent` on the second worker and waits for its start
   signal;
4. submits remaining owner-service jobs in deterministic longest-observed-first
   order;
5. lets either worker consume the next queued job when it becomes available;
6. records planned order, actual start order, maximum active workers, duration,
   isolated lane artifacts, and per-lane results.

The Full test phase now runs only `serial-integration` and
`repository-protected` after the mixed phase. Checkpoint scheduling is unchanged
and continues to execute all repository classes after its owner phase.

The Full evidence schema is advanced to
`nex.parallel_full_test_phase.v2`. The existing `owner_lanes` field is retained
for report compatibility and a canonical `mixed_lanes` alias is added.

## Deterministic Scheduling Hint

AE always starts first. Remaining owner jobs use the latest admitted duration
ordering:

```text
nex-cx -> nex-eos -> nex-ag -> nex-oa -> nex-runtime
-> nex-mo -> nex-wc -> nex-wa
```

The hint changes only queue order. It never changes test ownership, test
selection, or PASS/FAIL semantics.

## Verification

```text
./.venv/bin/pytest -q tests/test_parallel_quality_gate.py
35 passed in 0.79s

./.venv/bin/pytest -q \
  tests/test_parallel_quality_gate.py \
  tests/test_tiered_quality_gate.py
63 passed in 1.00s

./.venv/bin/python scripts/quality/run_parallel_quality_gate.py \
  inventory --tier full \
  --output reports/quality/parallel/w80-ca00i7-3-mixed-scheduler-20261207/inventory.json \
  --summary
parallel_quality_inventory=pass tier=full tests=1931 \
  source_unowned=324 source_multi_owned=78 \
  resolved_missing=0 resolved_duplicate=0
```

Focused scheduler assertions prove:

- actual start order begins with AE and repository-concurrent;
- the observed worker maximum is exactly two;
- remaining owner jobs are work-conserving;
- a three-process Full configuration fails before execution;
- combined coverage/JUnit inputs include every mixed and serial lane exactly
  once.

## Decision

The mixed scheduler is implemented but is not yet performance-admitted as the
final canonical profile. W80-CA00I.7.4 must first close protected repository
and database guards. Same-revision timing and coverage parity remain deferred
to W80-CA00I.7.5.
