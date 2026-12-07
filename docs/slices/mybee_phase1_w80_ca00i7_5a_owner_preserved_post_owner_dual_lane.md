# W80-CA00I.7.5A Owner-Preserved Post-Owner Dual-Lane Reconciliation

## Status

IMPLEMENTED / SAME-REVISION ADMISSION PENDING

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

## Promotion Rule

The implementation is not yet the default. It must repeat the exact-head
`.7.5` comparison and demonstrate:

- identical inventory and JUnit outcomes;
- statement and branch coverage maintained;
- at least `10%` wall-time improvement, target `15%`;
- protected execution only after both post-owner lanes pass.

Only then may W80-CA00I.7.6 promote `ca00i7` to the canonical wrapper.
