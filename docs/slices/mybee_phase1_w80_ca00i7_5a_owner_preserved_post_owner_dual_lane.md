# W80-CA00I.7.5A Owner-Preserved Post-Owner Dual-Lane Reconciliation

## Status

COMPLETE / CANDIDATE NOT ADMITTED

## Decision

The first W80-CA00I.7 candidate preserved correctness but improved wall time by
only `1.32%`. It started repository-concurrent before the remaining owner jobs,
which increased the owner/mixed critical path by `443.675s` and consumed most
of the removed standalone repository phase.

This corrective Slice keeps the two-process limit but moves concurrency to a
boundary with useful slack:

```text
OWNER PHASE
  worker A -> AE first -> remaining owners
  worker B -> owner services

POST-OWNER PHASE
  worker A -> serial-integration inventory
  worker B -> repository-concurrent inventory

PROTECTED PHASE
  one process -> repository-protected inventory
```

## Implementation

- `ca00i6` remains unchanged and remains the canonical default.
- `ca00i7` now reuses `execute_owner_service_lanes(..., max_parallel=2)`.
- `execute_post_owner_parallel_lanes()` starts the complete integration and
  repository-concurrent lanes with isolated artifacts and a hard two-process
  maximum.
- Both post-owner lanes must pass before repository-protected work starts.
- Coverage and JUnit merge consumes every owner, integration, repository, and
  protected artifact exactly once.
- Evidence publishes `post_owner_parallel_lanes` with planned/actual start
  order and observed maximum concurrency.
- The rejected initial mixed scheduler remains available for audit but is no
  longer selected by the `ca00i7` profile.

## Safety Boundary

Only manifest-admitted `REPOSITORY_CONCURRENT` tests may overlap integration.
They are read-only or resource-isolated and may not mutate service databases,
ports, processes, migration state, Docker state, or shared evidence paths.
Uncertain tests remain `REPOSITORY_PROTECTED` and execute afterward.

No product code, API, DB migration, coverage threshold, or test-selection
rule changed.

## Focused Verification

```text
./.venv/bin/python -m py_compile scripts/quality/run_parallel_quality_gate.py
./.venv/bin/pytest -q \
  tests/test_parallel_quality_gate.py \
  tests/test_tiered_quality_gate.py
```

Result: `68 passed`.

Full inventory admission:

```text
tests=1931
source_unowned=324
source_multi_owned=78
resolved_missing=0
resolved_duplicate=0
```

## Same-Revision Admission Result

- revision: `31e0f28f`
- inventory: `1,931` files, identical digest
  `sha256:57b08c7857a04126c177e464a30733e49023b266cdc05969adb736c9846bfe73`
- JUnit: `25,332` tests, `210` skipped, zero failures/errors
- statement coverage: `96.0051%` for both profiles
- branch coverage: `94.7261%` for both profiles
- `ca00i6`: `3,417.109s`
- corrected `ca00i7`: `3,149.174s`
- improvement: `267.935s`, or `7.84%`

| Phase | `ca00i6` | Corrected `ca00i7` |
| --- | ---: | ---: |
| Owner phase | 1,947.720s | 1,989.601s |
| Integration | 811.347s | 1,042.495s |
| Repository-concurrent | 535.822s | 711.005s |
| Post-owner critical path | 1,347.169s sequential | 1,042.497s concurrent |
| Repository-protected | 82.106s | 75.888s |

The new boundary saved substantial time and preserved every correctness
measure, but it did not meet the existing `10%` admission threshold. The
simultaneous CPU/coverage I/O load increased both lane durations enough to
leave the candidate about `74s` short of admission.

## Promotion Rule

The implementation is not yet the default. It must repeat the exact-head
`.7.5` comparison and demonstrate:

- identical inventory and JUnit outcomes;
- statement and branch coverage maintained;
- at least `10%` wall-time improvement, target `15%`;
- protected execution only after both post-owner lanes pass.

Only then may W80-CA00I.7.6 promote `ca00i7` to the canonical wrapper.

That rule was not met. `ca00i6` remains the canonical default and W80-CA00I.7.6
remains blocked.

## Recommended Corrective Boundary

Do not lower the threshold or add a third process. The next evidence-backed
option is a short `.7.5B` capacity Slice that starts integration first and
admits repository-concurrent after a bounded warm-up window. The repository
lane is shorter than integration when run alone, so a stagger can retain most
overlap while reducing peak contention. The delay must be configurable,
recorded in evidence, bypassed when integration finishes first, and admitted by
another same-revision comparison rather than hard-coded as a universal timing
assumption.

## Evidence

- `reports/quality/parallel/w80-ca00i7-5a-ca00i6-20261207/full-test-phase.json`
- `reports/quality/parallel/w80-ca00i7-5a-ca00i7-20261207/full-test-phase.json`
- `reports/coverage/w80-ca00i7-5a-ca00i6/coverage.json`
- `reports/coverage/w80-ca00i7-5a-ca00i6/junit.xml`
- `reports/coverage/w80-ca00i7-5a-ca00i7/coverage.json`
- `reports/coverage/w80-ca00i7-5a-ca00i7/junit.xml`
