# NeX MyBee W80-CA00I Parallel Owner-Service Quality Gate and Serial Protected Acceptance Boundary v1.0

**Status:** COMPLETE / W80-CA00I.1-.7 COMPLETE / CA00I.7 CANONICAL

**Predecessor:** W80-CA00H

**Boundary:** parallel owner-service unit/regression/coverage lanes -> isolated
coverage and report artifacts -> exact-once test inventory -> serial cross-service
protected acceptance -> unchanged final repository thresholds

**Database migration:** None. Product database schemas, service database
accounts, and runtime authority contracts are unchanged.

## 1. Purpose

The current Checkpoint and Repository Full Gates preserve strong regression
coverage but take approximately 40 to 50 minutes. The latest measured
Checkpoint Gate completed in `2305.328` seconds. The primary cause is serial
execution: the Checkpoint Gate executes the repository test tree in one pytest
process, while the Full Gate executes the repository pytest/coverage pass and
then hundreds of smoke and evidence commands sequentially.

NeX services already own independent test databases, database accounts,
migrations, and tables. W80-CA00I uses that ownership boundary to parallelize
service-local unit, regression, and coverage work. Cross-service protected
acceptance remains serial so that the final evidence still proves the same
integrated system behavior.

This amendment is a quality-orchestration change. It must not lower coverage
thresholds, skip tests, weaken protected acceptance, or replace the existing
serial Gate until exact equivalence is demonstrated.

## 2. Measured Entry Baseline

The source-backed entry inventory on 2026-11-27 is:

| Signal | Baseline |
| --- | ---: |
| Latest Checkpoint duration | `2305.328s` |
| Repository test files matching `test_*.py` | `1876` |
| Files selected by current service profiles | `1555` |
| Files outside all current service profiles | `321` |
| Files selected by more than one service profile | `77` |
| Full Gate Python smoke/quality/deployment commands after pytest | approximately `798` |
| Available development host capacity | `16 CPU`, `31 GiB RAM` |

The `321` unowned and `77` multi-owned files prohibit replacing the canonical
serial Gate by simply launching the current Slice Gates in parallel. Test
ownership reconciliation is therefore an admission requirement, not optional
cleanup.

## 3. Canonical Decisions

### 3.1 Parallel boundary

Service-local unit, regression, and coverage execution SHOULD run concurrently.
The first admitted lanes are:

1. `nex-ae-api`, started first because it is the current critical path;
2. `nex-eos`;
3. `nex-wc`;
4. `nex-oa`.

Additional owner-service lanes may be admitted after the first four prove
stable. The admitted default maximum concurrency is four. The limit is
configurable but must not default to an unbounded service count.

The default of four is evidence-based. On the same repository revision, the
complete four-lane owner phase finished in `1115.075s`. A controlled three-lane
comparison finished the same owner inventory in `1237.235s`. Three lanes made
individual pytest processes faster, but delayed the later runtime lane and
increased the owner-phase critical path by `122.160s`. The serial integration
and repository phases are independent of this setting, so four remains the
faster repository Checkpoint default.

### 3.2 Serial boundary

The following remain serial after all owner-service lanes pass:

- tests that intentionally span more than one service authority;
- actual cross-service PostgreSQL protected smoke;
- migration, backup, restart, replay, and zero-residue acceptance that touches
  more than one service database;
- installed Docker Compose and shared-port acceptance;
- authenticated Playwright journeys;
- live-provider acceptance;
- final evidence reconciliation and release decision.

A test is not made parallel merely because its services use separate databases.
If it verifies a cross-service transaction, delivery, authority, or restart
contract, it belongs to the serial integration lane.

### 3.3 Database identity

Each parallel service lane must fail closed before execution unless its admitted
test database and account are distinct from every other active lane. Service
database independence prevents correctness collisions; shared PostgreSQL CPU,
I/O, and connection capacity remain observable performance constraints.

No lane may reset, migrate, or truncate another service's database. A test that
requires that behavior is cross-service and must run serially.

## 4. Exact-Once Test Ownership

The parallel runner must build a canonical repository test inventory before it
starts any lane.

For every collected test file:

- exactly one owner-service lane, or
- exactly one serial `integration/repository` lane

must be selected. Missing ownership, ambiguous ownership without an explicit
resolution, duplicate execution, and inventory drift all fail before pytest.

The inventory receipt records:

- repository revision;
- collected test paths and stable digest;
- assigned lane for every path;
- reason for serial classification;
- missing and duplicate counts, which must both be zero after resolution;
- lane test counts and ownership digest.

Current filename globs remain useful discovery inputs but are not sufficient as
the final authority. Cross-service tests and non-service quality/closure tests
require explicit canonical ownership.

## 5. Coverage and Report Isolation

Every parallel lane writes to a unique run-scoped directory:

```text
reports/quality/parallel/<run-id>/<lane>/
  coverage.json
  junit.xml
  stdout.log
  stderr.log
  evidence.json
```

Raw coverage data also uses a unique `COVERAGE_FILE`, for example:

```text
.coverage.<run-id>.nex-ae-api
.coverage.<run-id>.nex-eos
.coverage.<run-id>.nex-wc
.coverage.<run-id>.nex-oa
```

No parallel process may write the shared `reports/coverage/coverage.json`,
`reports/coverage/junit.xml`, `checkpoint-latest.json`, `slice-latest.json`, or
another lane's evidence.

After all parallel lanes and the serial integration lane pass, the orchestrator
combines the raw coverage data and produces one canonical repository coverage
report. Existing statement and branch thresholds remain unchanged and are
evaluated only against that combined report. Service-local threshold checks are
additional owner-quality evidence, not substitutes for the repository check.

## 6. Gate Execution Model

The admitted execution order is:

```text
SERIAL PREFLIGHT
  -> revision / environment / database identity admission
  -> exact-once test ownership inventory

PARALLEL OWNER-SERVICE PHASE (max 4 initially)
  -> AE API
  -> EOS
  -> WC
  -> OA
  -> later admitted service lanes

SERIAL INTEGRATION PHASE
  -> unowned/reconciled repository tests
  -> cross-service protected PostgreSQL
  -> Compose / restart / Playwright / live-provider acceptance

SERIAL CLOSURE
  -> coverage combine and unchanged thresholds
  -> contract and transition audits
  -> evidence manifest and final Gate decision
```

Failure in preflight prevents all test execution. Parallel lane failures are
reported independently; no protected phase begins unless every required lane
passes. The final Gate is PASS only when the complete inventory, combined
coverage, protected acceptance, and closure all pass.

## 7. Compatibility and Rollback

The current serial commands remain canonical fallback entrypoints throughout
implementation. Parallel execution is enabled explicitly and can be disabled
without a source rollback.

The implementation provides controls equivalent to:

```text
NEX_QUALITY_GATE_EXECUTION=serial|parallel
NEX_QUALITY_GATE_MAX_PARALLEL=4
```

`parallel` is admitted for both the Checkpoint Gate and the Repository Full
Gate, with different bounded concurrency profiles. Checkpoint retains its
four-lane admission. Full uses exactly two work-conserving owner lanes because
the admitted two-lane run was faster than both the rejected four-lane
experiment and the canonical serial test phase. AE remains the first submitted
owner lane, while either worker may consume the remaining queue after finishing
its current lane.

The Full Gate defaults to `parallel` with
`NEX_QUALITY_GATE_MAX_PARALLEL=2`. Any other Full parallel lane count and any
partial pytest selector fail before test execution. `serial` preserves the
original monolithic pytest/coverage phase as the immediate rollback path. The
cross-service integration, repository closure, threshold, contract, frontend,
protected smoke, and final closure phases remain serial and unchanged.

## 8. Implementation Slices

### W80-CA00I.1 - Timing and Exact-Once Ownership Inventory

- add per-command and per-phase timing evidence;
- reconcile all test files to one owner or the serial integration lane;
- add missing, duplicate, and inventory-drift guards.

**As-Built:** COMPLETE. Checkpoint and Full inventories assign every discovered
test exactly once. The entry profile ambiguity is retained as an observable
source signal, while resolved missing and duplicate counts are both zero.

### W80-CA00I.2 - Run-Scoped Coverage and Report Isolation

- isolate raw coverage, JSON coverage, JUnit, logs, and lane evidence;
- add collision tests for concurrent writers;
- preserve current service coverage ownership reports.

**As-Built:** COMPLETE. Every lane now receives an isolated run-scoped raw
coverage file, JSON report, JUnit report, stdout/stderr log, and evidence file.
Duplicate lane claims and any artifact-path collision fail before test execution.

### W80-CA00I.3 - Bounded Parallel Owner-Service Orchestrator

- start AE first and execute admitted owner lanes with bounded concurrency;
- collect every lane result and duration;
- retain an explicit serial fallback and fail-closed cancellation behavior.

**As-Built:** COMPLETE. The orchestrator guarantees AE starts before the other
submitted owner lanes, limits concurrency, records isolated lane results, and
returns failure if any owner lane fails. The first actual four-lane Checkpoint
pilot passed in `787.610s` with no artifact collision.

### W80-CA00I.4 - Checkpoint Gate Parallel Admission

- compare serial and parallel test inventory and results on the same revision;
- combine coverage and apply unchanged thresholds;
- admit parallel Checkpoint only after parity and timing evidence pass.

**As-Built:** COMPLETE. The exact-once parallel Checkpoint executed `1761`
test files and passed in `1988.144s`, compared with the latest canonical serial
Checkpoint at `2305.328s`. Combined statement coverage was `98.09%` and branch
coverage was `96.48%`, above the unchanged `95%` and `94%` Checkpoint
thresholds. The serial fallback remains the default unless
`NEX_QUALITY_GATE_EXECUTION=parallel` is selected. A same-revision three-lane
comparison proved that four owner lanes are faster for the current inventory.

### W80-CA00I.5 - Repository Full Gate and Protected Serial Closure

- retain cross-service protected acceptance as a serial phase;
- classify Full Gate smoke commands by owner and mutation boundary;
- prove report isolation, no DB collision, exact coverage parity, and serial
  rollback;
- record before/after duration and final As-Built evidence.

**As-Built:** COMPLETE. A same-revision four-lane Full test-phase experiment
executed all `1877` files with statement coverage `96.11%` and branch coverage
`94.91%`, but required `3676.517s`. The canonical serial Full test phase then
executed `24344` tests with `199` protected skips in `3318.71s`, preserving the
same coverage totals and finishing `357.807s` faster. The complete canonical
Full Gate passed in `4200s`; product coverage was `98.09%` statement and
`96.48%` branch, while harness coverage was `93.59%` and `91.64%`.

The Full Gate therefore remains serial and explicitly rejects parallel mode.
Cross-service protected acceptance, frontend tests/builds, contract audits, and
repository closure remain unchanged. The diagnostic parallel runner retains
isolated reports and exact-once inventory evidence, but cannot be used as the
canonical release gate.

Further Full Gate optimization requires classifying the `322` repository and
historical closure files that currently run after owner lanes, and avoiding the
per-lane cost of measuring the complete source tree. Increasing or decreasing
lane count alone is not an admitted optimization.

### W80-CA00I.6 - Two-Lane Full Gate Admission and Evidence Closure

- start AE first and execute owner-service Full tests through exactly two
  work-conserving workers;
- retain exact-once ownership, isolated coverage/JUnit/log paths, and unchanged
  `96%` statement / `94%` branch thresholds;
- execute cross-service integration, repository history, frontend, protected
  smoke, and closure commands serially after the owner lanes pass;
- reject non-two-lane parallel budgets and partial pytest selectors before
  mutation;
- retain `NEX_QUALITY_GATE_EXECUTION=serial` as the source-compatible rollback.

**Admission evidence:** PASS. The controlled two-lane Full test phase executed
all `1877` files and produced `24344 passed`, `199 skipped`, statement coverage
`96.11%`, and branch coverage `94.91%` in `2859.346s`. It was `817.171s`
(`22.23%`) faster than the rejected four-lane experiment and `459.364s`
(`13.84%`) faster than the canonical serial pytest/coverage phase. The owner
phase completed in `1074.652s` with `98.94%` two-worker utilization. The
unchanged serial contract, frontend, smoke, protected, and closure tail then
completed successfully.

**As-Built closure:** PASS. Revision
`4e229c7c49ca0b765ca94ed3d5a26ad3c5464986` re-ran the canonical wrapper with
run ID `w80-ca00i6-admission-20261129` and no execution-mode override. The
exact-head run executed all `1877` files with `24346 passed`, `199 skipped`, and
no failures in `2977.684s`; statement coverage was `96.11%` and branch coverage
was `94.91%`. Owner lanes used exact concurrency `2` and completed in
`1120.747s`; serial integration passed in `154.062s` and serial repository
history passed in `1675.096s`. The unchanged contract, frontend, smoke,
protected-boundary, and closure tail completed with wrapper exit `0`. Serial
rollback remains
`NEX_QUALITY_GATE_EXECUTION=serial scripts/quality/run_quality_gate.sh`.

### W80-CA00I.7 - Repository-Reconciled Bounded Post-Owner Overlap

- preserve the admitted two-worker owner-service phase from `.6`;
- explicitly classify repository tests by ownership and mutable-resource risk;
- start serial integration first, then admit repository-concurrent work after
  the frozen `300s` warm-up;
- retain repository-protected work and the complete release tail serially;
- preserve `.6` and monolithic serial execution as immediate rollback paths.

**As-Built closure:** PASS. After same-revision `.6`/`.7` comparison admitted
the candidate with a `16.0187%` improvement, revision `fdbd223c` promoted `.7`
to the canonical shell, Python API, and CLI defaults. The no-override canonical
wrapper executed all `1,931` files in `3,026.465s` and produced `25,340` tests,
`210` skips, zero failures/errors, `96.005230%` statement coverage, and
`94.723284%` branch coverage. Exact `300s` warm-up, two maximum workers,
protected serial ordering, complete release tail, and rollback contracts all
passed. No product API, database migration, or runtime topology changed.

## 9. Acceptance Criteria

| Case | Required result |
| --- | --- |
| Owner-service tests run together | Distinct DB identities and report paths; no collision |
| One test matches two service profiles | Explicitly resolved or serially classified before execution |
| One test matches no profile | Explicit repository/integration ownership; never silently skipped |
| Lane fails | Protected phase does not start; lane-specific diagnostics remain available |
| All lanes pass | Raw coverage combines into one canonical report |
| Combined coverage | Existing statement and branch thresholds pass unchanged |
| Cross-service PostgreSQL test | Runs only in the serial protected phase |
| Playwright/live-provider acceptance | Runs serially after owner lanes |
| Parallel/serial parity | Same canonical inventory and equivalent PASS/FAIL result |
| Parallel execution disabled | Existing serial Gate remains runnable without source rollback |

The Checkpoint target was achieved: four-lane execution reduced the measured
wall time by `317.184s` (`13.76%`). The Repository Full Gate target was later
achieved by reducing owner concurrency to two lanes, which reduced the complete
pytest/coverage phase by `459.364s` (`13.84%`) relative to serial while
preserving inventory and coverage. Regression completeness and evidence
integrity continue to take precedence over elapsed time.

## 10. Non-Goals

W80-CA00I does not:

- lower statement or branch coverage thresholds;
- skip slow, protected, browser, PostgreSQL, or live tests;
- create shared product tables or change service database ownership;
- run cross-service mutation journeys concurrently;
- introduce unbounded pytest or smoke concurrency;
- infer test ownership only from a convenient filename when authority is
  ambiguous;
- replace the serial Gate before parity evidence passes;
- change product behavior, service APIs, migrations, or runtime deployment.

## 11. Stop Conditions

Implementation stops for a decision if:

- complete exact-once ownership cannot be established;
- combined coverage cannot reproduce the serial Gate totals within an explained
  tool-level tolerance;
- a service test mutates another service database;
- parallel execution causes nondeterministic test or evidence results;
- report isolation requires changing product-owned evidence semantics;
- PostgreSQL, Docker, port, browser, or provider contention makes the protected
  phase unreliable;
- serial fallback cannot reproduce the current canonical Gate.

## 12. Closure Contract

```text
OWNER-SERVICE UNIT/REGRESSION/COVERAGE       = PARALLEL
CROSS-SERVICE PROTECTED ACCEPTANCE           = SERIAL
CHECKPOINT MAXIMUM PARALLEL LANES             = 4
FULL MAXIMUM PARALLEL LANES                   = 2 EXACT
CHECKPOINT GATE EXECUTION                     = PARALLEL ADMITTED
REPOSITORY FULL GATE EXECUTION                = TWO-LANE PARALLEL ADMITTED
AE LANE START ORDER                           = FIRST
TEST FILE OWNERSHIP                           = EXACTLY ONCE
MISSING OR AMBIGUOUS OWNERSHIP                = FAIL CLOSED
COVERAGE/REPORT PATHS                         = RUN- AND LANE-SCOPED
FINAL COVERAGE                                = COMBINED REPOSITORY REPORT
STATEMENT/BRANCH THRESHOLDS                   = UNCHANGED
SERIAL FALLBACK                               = REQUIRED AND SOURCE-COMPATIBLE
PRODUCT DATABASE/API/MIGRATION CHANGE         = NONE
```

W80-CA00I is complete through `.7` with a four-lane Checkpoint admission and a
canonical exact two-worker Repository Full Gate. The Full Gate preserves the
`.6` owner phase and uses an admitted `300s` post-owner overlap for safe
repository-concurrent work. Both paths preserve complete test inventory,
isolated artifacts, unchanged coverage, deterministic results, and working
`.6` and serial rollbacks. Cross-service and protected acceptance remain
strictly serial.
