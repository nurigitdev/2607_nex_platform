# W80-CA00I.6 Two-Lane Full Gate Admission and Evidence Closure

## Status

Complete. This Slice promotes the measured two-lane Full pytest/coverage phase
into the canonical Repository Full Gate while preserving the unchanged serial
protected closure and the original serial rollback path.

## Admission Decision

- Full owner-service concurrency is exactly `2`.
- AE is submitted first.
- Workers consume the remaining owner queue dynamically; no lane is reserved
  idle after AE completes.
- Cross-service integration, repository history, coverage thresholds, contract
  audits, frontend acceptance, protected smoke, and closure remain serial.
- `NEX_QUALITY_GATE_EXECUTION=serial` restores the original test phase without
  a source rollback.
- A non-two-lane parallel budget or a partial pytest selector fails before test
  execution.

## Pre-Implementation Evidence

| Measurement | Two-lane Full | Rejected four-lane Full | Serial Full test phase |
| --- | ---: | ---: | ---: |
| Test files | `1877` | `1877` | `1877` |
| Python result | `24344 passed`, `199 skipped` | equivalent inventory | `24344 passed`, `199 skipped` |
| Test-phase duration | `2859.346s` | `3676.517s` | `3318.71s` |
| Statement / branch | `96.11% / 94.91%` | `96.11% / 94.91%` | `96.11% / 94.91%` |
| Owner duration | `1074.652s` | `1311.209s` | not partitioned |

The two-lane run saved `817.171s` (`22.23%`) relative to four lanes and
`459.364s` (`13.84%`) relative to serial. Its owner-worker utilization was
`98.94%`.

## Verification Contract

1. Focused quality-gate tests cover default admission, serial fallback,
   non-two-lane rejection, selector rejection, inventory, coverage merge, and
   fail-closed lane behavior.
2. The canonical parallel Full Gate executes from one clean implementation
   revision.
3. Combined JUnit totals and statement/branch coverage remain unchanged.
4. The serial protected tail completes after the parallel test phase.
5. The final evidence section records revision, run identity, duration,
   coverage, result, and rollback command.

## Final Evidence

The exact implementation-revision Repository Full Gate passed through the
canonical wrapper without an execution-mode override.

| Evidence | Result |
| --- | --- |
| Revision | `4e229c7c49ca0b765ca94ed3d5a26ad3c5464986` |
| Run ID | `w80-ca00i6-admission-20261129` |
| Status | `PASS` / canonical wrapper exit `0` |
| Inventory | `1877` files, digest `sha256:a5623274b5a0910903497adbe22919264a48d3a1948ff4d16c2a87124d8a51bb` |
| Python result | `24346 passed`, `199 skipped`, `0 failed` (`24545` total) |
| Full test-phase duration | `2977.684s` |
| Owner phase | `1120.747s`, exact concurrency `2`, AE submitted first |
| Serial integration | `PASS`, `154.062s` |
| Serial repository | `PASS`, `1675.096s` |
| Coverage combine / JSON | `0.844s` / `26.591s` |
| Statement / branch | `96.11%` / `94.91%` |
| Product statement / branch | `98.09%` / `96.48%` |
| Harness statement / branch | `93.59%` / `91.64%` |
| Serial rollback | `NEX_QUALITY_GATE_EXECUTION=serial scripts/quality/run_quality_gate.sh` |

The contract, frontend, deterministic smoke, protected-boundary, and closure
tail then completed serially. Protected PostgreSQL, browser, and live-provider
checks that were not enabled remained explicit skips; they were not removed
from the gate. Existing non-blocking Starlette/httpx deprecation, Vite
module-directive, bundle-size, and npm-version notices remain visible.

Canonical machine-readable evidence is written to
`reports/quality/full-test-phase-parallel-latest.json`, with run-scoped lane
evidence under
`reports/quality/parallel/w80-ca00i6-admission-20261129/`. The combined reports
are `reports/coverage/coverage.json` and `reports/coverage/junit.xml`.
