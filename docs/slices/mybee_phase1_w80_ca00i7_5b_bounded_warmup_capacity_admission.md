# W80-CA00I.7.5B Bounded Warm-up Post-Owner Capacity Admission

## Status

COMPLETE / CANDIDATE NOT ADMITTED

## Purpose

W80-CA00I.7.5A reduced Full Gate time by `7.84%`, but starting integration and
repository-concurrent simultaneously increased their individual durations from
`811.347s`/`535.822s` to `1,042.495s`/`711.005s`. The candidate remained about
`74s` short of the existing `10%` admission threshold.

This Slice retains the approved two-process topology while reducing the initial
CPU and coverage-I/O contention.

## Runtime Contract

1. Complete the unchanged two-worker owner phase.
2. Start serial-integration first.
3. Observe a bounded warm-up window, default `180s`.
4. If integration is still running, start repository-concurrent on worker B.
5. If integration completes successfully during warm-up, start repository
   afterward without overlap.
6. If integration fails during warm-up, do not start repository or protected
   work.
7. Start repository-protected only after every executed post-owner lane passes.

The warm-up may be configured with:

```text
NEX_QUALITY_GATE_POST_OWNER_WARMUP_SECONDS
```

Allowed range: `0..600` seconds. Invalid, non-finite, or out-of-range values
fail before pytest execution.

## Evidence Contract

`post-owner-parallel.json` schema v2 records:

- configured and actual warm-up seconds;
- planned and actual lane start order;
- repository start reason;
- whether overlap was admitted;
- maximum active pytest process count;
- isolated lane artifacts and durations.

## Focused Verification

```text
./.venv/bin/python -m py_compile scripts/quality/run_parallel_quality_gate.py
./.venv/bin/pytest -q \
  tests/test_parallel_quality_gate.py \
  tests/test_tiered_quality_gate.py
```

Result: `75 passed`.

The tests cover timed overlap, integration-completed bypass, fast integration
failure, hard two-process limit, artifact isolation, and warm-up value/range
rejection.

## Non-Goals

- no third pytest process;
- no test removal or threshold reduction;
- no product/API/DB migration change;
- no repository-protected overlap;
- no permanent promotion before same-revision admission.

## Admission Rule

Repeat `ca00i6` and warm-up `ca00i7` on one immutable revision. Inventory,
JUnit, and coverage must be equivalent, and wall-time improvement must remain
at least `10%`, with `15%` as the target. Until then `ca00i6` remains the
canonical default.

## Same-Revision Result

- revision: `d27c6cd8`
- inventory: `1,931` files
- inventory digest:
  `sha256:7e961a21fe7c3bc829b8d6b1d47dedcca3f8733dd57c489b78e913ca2a7c1460`
- JUnit: `25,339` tests, `210` skipped, zero failures/errors
- statement coverage: `96.0052%` for both profiles
- branch coverage: `94.7233%` for both profiles
- baseline `ca00i6`: `3,529.723s`
- `180s` warm-up `ca00i7`: `3,236.750s`
- improvement: `292.973s`, or `8.30%`

| Phase | `ca00i6` | `180s` warm-up candidate |
| --- | ---: | ---: |
| Owner phase | 2,014.770s | 2,064.919s |
| Integration | 836.270s | 1,040.795s |
| Repository-concurrent | 551.066s | 756.418s |
| Post-owner critical path | 1,387.336s sequential | 1,040.797s staggered |
| Repository-protected | 90.818s | 91.086s |

Warm-up evidence:

```text
warmup_seconds=180.0
warmup_elapsed_seconds=180.0
repository_start_reason=WARMUP_ELAPSED
overlap_admitted=true
maximum_active_workers=2
```

The warm-up candidate improved on `.7.5A` but remained below `10%`. It is not
promoted, and `ca00i6` remains canonical.

## Evidence

- `reports/quality/parallel/w80-ca00i7-5b-ca00i6-20261207/full-test-phase.json`
- `reports/quality/parallel/w80-ca00i7-5b-ca00i7-20261207/full-test-phase.json`
- `reports/coverage/w80-ca00i7-5b-ca00i6/coverage.json`
- `reports/coverage/w80-ca00i7-5b-ca00i6/junit.xml`
- `reports/coverage/w80-ca00i7-5b-ca00i7/coverage.json`
- `reports/coverage/w80-ca00i7-5b-ca00i7/junit.xml`

## Next Decision

Do not lower the admission threshold or introduce a third process. A further
exploratory capacity run may use the already admitted environment override with
a `300s` warm-up. That run should be treated as characterization, not automatic
promotion. If it demonstrates sufficient margin, the selected default still
requires a fresh exact-head baseline/candidate admission before `.7.6`.
