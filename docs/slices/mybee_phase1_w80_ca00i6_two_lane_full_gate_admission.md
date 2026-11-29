# W80-CA00I.6 Two-Lane Full Gate Admission and Evidence Closure

## Status

Implementation in progress. This Slice promotes the measured two-lane Full
pytest/coverage phase into the canonical Repository Full Gate while preserving
the unchanged serial protected closure and the original serial rollback path.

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

Pending the exact implementation-revision Full Gate run.
