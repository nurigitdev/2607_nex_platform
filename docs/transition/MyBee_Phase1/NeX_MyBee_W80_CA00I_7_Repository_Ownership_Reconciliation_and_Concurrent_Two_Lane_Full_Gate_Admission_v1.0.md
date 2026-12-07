# NeX MyBee W80-CA00I.7 Repository Ownership Reconciliation and Concurrent Two-Lane Full Gate Admission v1.0

**Status:** COMPLETE / W80-CA00I.7.1-.7.6 COMPLETE / CANONICAL PROFILE ADMITTED

**Predecessor:** W80-CA00I.6

**Boundary:** repository-unowned test reconciliation -> explicit execution-risk
classification -> exact two-process mixed queue -> serial cross-service and
protected closure -> unchanged Full Gate coverage and rollback contract

**Database migration:** None. Product schemas, migration heads, service
database accounts, and runtime APIs are unchanged.

## 1. Purpose

W80-CA00I.6 admitted an exact two-lane Repository Full Gate, but its pytest
phase still executes three large phases in sequence:

1. two-worker owner-service lanes;
2. serial integration tests;
3. serial repository tests.

The third phase is now the dominant pytest critical path. Its current
`serial-repository` name does not prove that every assigned test requires
serialization. The inventory assigns every test that is absent from the
filename-based service profiles to that lane as `REPOSITORY_UNOWNED`, including
service-local historical closure tests, repository-only contract tests, and
tests that may exercise protected PostgreSQL or external resources.

W80-CA00I.7 reconciles that ambiguity. It permits only repository tests proven
safe for concurrent execution to share the existing two-process budget with
owner-service work. Cross-service mutation, protected PostgreSQL, Docker,
shared-port, browser, live-provider, restart, and release-decision work remains
serial. The amendment does not use development databases as disposable test
isolation.

## 2. Source-Backed Entry Baseline

The latest completed Full pytest/coverage evidence is
`reports/quality/full-test-phase-parallel-latest.json`, run ID
`w80-ca00p6-20261206-r4`.

| Signal | Measured baseline |
| --- | ---: |
| Repository test files | `1931` |
| Owner-service files | `1453` |
| Serial integration files | `154` |
| Serial repository files | `324` |
| Owner-service phase | `1518.641s` |
| Sum of owner-lane worker time | `2889.674s` |
| Serial integration phase | `234.967s` |
| Serial repository phase | `2081.499s` |
| Coverage combine/JSON closure | `30.379s` |
| Complete pytest/coverage phase | `3865.802s` |
| Full Gate statement coverage | `96.01%` |
| Full Gate branch coverage | `94.75%` |

The ownership inventory classifies all `324` repository files with the same
reason, `REPOSITORY_UNOWNED`. A source-text diagnostic found PostgreSQL-related
signals in `162` files, explicit test-database signals in `66`, development-
database signals in `6`, and protected/live opt-in signals in `42`. These
counts overlap and are diagnostic only. They prove that all `324` files must
not be admitted concurrently as one undifferentiated lane.

The current orchestrator also passes the same inherited environment to owner
and serial lanes. It does not currently remap repository tests from
`nex_*_test` to `nex_*_dev`. Database selection is therefore not the existing
reason for serial ordering; the ordering is an orchestration and ownership
policy.

## 3. Canonical Decisions

### 3.1 Development databases are not test isolation

`nex_*_dev` databases MUST NOT be introduced as concurrent Full Gate targets.
They may contain developer state, may have non-repeatable migration or seed
state, and are not admitted as destructive regression targets. A test that
mutates PostgreSQL must continue to use an admitted `nex_*_test` database and
service account.

If a future test genuinely requires an independent concurrent copy of the same
service database, it must use a run-scoped test database or schema with explicit
creation, migration, identity admission, cleanup, and zero-residue evidence.
That capability is outside this amendment and cannot be approximated with a
development database.

### 3.2 Repository ownership is explicit

Every current `REPOSITORY_UNOWNED` test must be assigned exactly one canonical
execution class:

| Class | Meaning | Execution |
| --- | --- | --- |
| `OWNER_SERVICE` | One service owns the behavior and any mutable resource | Existing owner-service queue |
| `REPOSITORY_CONCURRENT` | Repository/contract/history test with no shared mutable runtime resource | Mixed two-process queue |
| `SERIAL_INTEGRATION` | Multiple service authorities or a cross-service transaction | Serial integration |
| `REPOSITORY_PROTECTED` | PostgreSQL mutation, Docker, port, browser, provider, restart, backup, migration, or shared evidence boundary not proven independent | Serial protected repository phase |

Filename inference MAY propose an owner but MUST NOT be the final authority.
The canonical source is an explicit, reviewable ownership and execution-risk
manifest. The inventory still discovers every `test_*.py` file and fails closed
for missing, duplicate, stale, or conflicting manifest entries.

### 3.3 Concurrent admission is resource-based

A repository test is eligible for `REPOSITORY_CONCURRENT` only when it proves
all of the following:

- no PostgreSQL write, reset, migration, truncate, or seed mutation;
- no Docker Compose lifecycle or shared container mutation;
- no fixed/shared TCP port, browser session, or local daemon ownership;
- no remote provider or timing-sensitive live dependency;
- no mutation of canonical `reports/`, coverage, latest-pointer, lock, or
  release evidence paths outside its run-scoped lane directory;
- no dependency on another lane having already executed;
- deterministic replay under an isolated temporary directory and inherited
  read-only repository revision.

Tests that only inspect PostgreSQL-related source or documentation are not
automatically protected. Tests that call a smoke runner in mocked or dry-run
mode are admitted only when their tests prove that no external mutation occurs.
Ambiguity resolves to `REPOSITORY_PROTECTED`.

### 3.4 Full Gate retains the proven two-worker owner phase

W80-CA00I.7 does not restore the rejected three- or four-process Full Gate.
The admitted maximum remains exactly `2` active pytest processes. Corrective
Slice `.7.5A` supersedes the initial `.7.3` mixed-owner scheduling decision:

1. the existing W80-CA00I.6 two-worker owner phase is preserved unchanged;
2. worker A starts `nex-ae-api` first;
3. worker B starts the next owner-service lane;
4. both workers consume only owner-service jobs until all owners pass;
5. repository-concurrent work does not occupy an owner worker;
6. no third pytest process is started.

### 3.5 Post-owner dual lane and protected closure

After every owner-service job passes, the Gate admits at most two pytest
processes with a bounded warm-up:

1. worker A starts the complete serial-integration inventory as one lane;
2. after the configured warm-up, worker B runs only manifest-admitted
   repository-concurrent tests if integration is still active;
3. when integration completes during warm-up, repository work starts afterward
   without overlap; an integration failure prevents repository execution;
4. both executed lanes must pass before repository-protected tests start;
5. repository-protected tests, coverage/JUnit merge, and the existing contract,
   migration, smoke, Compose, Playwright, live-provider, zero-residue, and
   release closure tail remain serial.

Repository-concurrent tests remain read-only or resource-isolated by manifest.
They may overlap the integration lane but may not mutate its service databases,
ports, processes, or evidence paths. Any ambiguity remains
`REPOSITORY_PROTECTED`.

## 4. Target Execution Model

```text
SERIAL PREFLIGHT
  -> exact revision and environment admission
  -> discover complete repository test inventory
  -> validate explicit owner/risk manifest
  -> reject missing, duplicate, stale, or conflicting assignment
  -> reject development-database use for mutating tests

OWNER TWO-PROCESS PHASE
  worker A -> AE first -> remaining owner jobs
  worker B -> owner jobs
  active pytest process count <= 2 at all times

POST-OWNER TWO-PROCESS PHASE
  worker A -> cross-service integration
  bounded warm-up
  worker B -> repository-concurrent when integration remains active

SERIAL PROTECTED PHASE
  -> repository-protected tests after both post-owner lanes pass
  -> actual PostgreSQL / Compose / restart / browser / provider acceptance

SERIAL CLOSURE
  -> merge lane coverage and JUnit
  -> unchanged thresholds
  -> contract/evidence/release reconciliation
```

## 5. Artifact and Coverage Contract

Existing run- and lane-scoped artifacts remain mandatory:

```text
reports/quality/parallel/<run-id>/<lane-or-shard>/
  .coverage
  coverage.json
  junit.xml
  stdout.log
  stderr.log
  evidence.json
```

The new ownership manifest and scheduler receipt must record:

- repository revision and inventory digest;
- every test path, owner, execution class, and classification reason;
- mutable-resource declarations and admitted database identities;
- queue submission, start, finish, worker, and duration;
- maximum observed pytest concurrency;
- missing, duplicate, stale, and conflicting assignment counts;
- raw coverage and JUnit input digests;
- final combined coverage and test totals.

Coverage is combined only after all required pytest jobs pass. On the same
revision, the combined result must be equal to or higher than the canonical
serial result. Repository thresholds remain `96%` statement and `94%` branch;
this amendment does not lower or round around either threshold.

## 6. Implementation Slices

### W80-CA00I.7.1 - Repository Ownership and Mutation Inventory

- classify the current `324` repository-unowned files;
- record owner, external dependency, mutable resource, and protected reason;
- add diagnostics for database, Docker, port, browser, provider, report-path,
  migration, restart, and live opt-in signals;
- produce a reviewed baseline without changing execution order.

**As-Built:** COMPLETE. Exact-head inventory
`sha256:48add5ce5a025cdeba6988c5c88f2aabcf4eeee26e78eb278104855bae153d2e`
retains all `324` repository-unowned tests in the serial lane while recording
source digests, overlapping owner hints, and nine mutable-resource risk signal
classes. Resolved missing and duplicate counts remain zero. The evidence is
documented in
[`mybee_phase1_w80_ca00i7_1_repository_ownership_mutation_inventory.md`](../../slices/mybee_phase1_w80_ca00i7_1_repository_ownership_mutation_inventory.md).

### W80-CA00I.7.2 - Canonical Ownership and Execution-Risk Manifest

- add the explicit manifest consumed by the inventory builder;
- move service-local files into owner profiles without duplicate execution;
- introduce `REPOSITORY_CONCURRENT` and `REPOSITORY_PROTECTED` classes;
- fail closed for newly discovered unclassified tests and stale manifest paths.

**As-Built:** COMPLETE. Manifest
`sha256:45d27cb0f19199507edd78f9f65760b675ff54deeefb5400d43f258909d07873`
explicitly classifies all `324` previously unowned files as `101` owner-service,
`128` repository-concurrent, `75` serial-integration, and `20`
repository-protected tests. Missing, duplicate, stale path, source digest, and
risk-signal drift fail before pytest. Evidence is documented in
[`mybee_phase1_w80_ca00i7_2_canonical_ownership_execution_risk_manifest.md`](../../slices/mybee_phase1_w80_ca00i7_2_canonical_ownership_execution_risk_manifest.md).

### W80-CA00I.7.3 - Mixed Two-Process Work-Conserving Scheduler

- start AE first and repository-concurrent second;
- schedule remaining owner jobs across the same two workers;
- preserve isolated artifacts, exact-once execution, failure cancellation, and
  deterministic evidence;
- enforce a hard maximum of two active pytest processes.

**As-Built:** COMPLETE. The Full Gate now starts AE first and the admitted
repository-concurrent lane second, then schedules remaining owner jobs through
the same exact two-worker pool. Evidence records planned and actual start order
and observed maximum concurrency. Integration and protected repository work do
not enter the mixed queue. Focused evidence is documented in
[`mybee_phase1_w80_ca00i7_3_mixed_two_process_scheduler.md`](../../slices/mybee_phase1_w80_ca00i7_3_mixed_two_process_scheduler.md).

### W80-CA00I.7.4 - Protected Repository and Database Guard Closure

- keep integration and protected repository tests serial;
- reject mutating `nex_*_dev` targets;
- prove admitted `nex_*_test` identities and zero residue;
- retain Docker, browser, provider, restart, migration, and shared-port work in
  the serial closure.

**As-Built:** COMPLETE. The protected lane contains `20` manifest-admitted
tests and executes after `229` serial-integration tests. It identifies `13`
referenced database environment keys, rejects development targets and invalid
test identities before pytest, and records no URL or credential. Focused
evidence is documented in
[`mybee_phase1_w80_ca00i7_4_protected_repository_database_guard.md`](../../slices/mybee_phase1_w80_ca00i7_4_protected_repository_database_guard.md).

### W80-CA00I.7.5 - Same-Revision Parity and Performance Admission

- execute the existing `.6` profile and the candidate `.7` profile on the same
  revision and environment;
- compare exact inventory, passed/skipped totals, coverage, JUnit, and residue;
- admit `.7` only if correctness is equivalent and wall time improves by at
  least `10%`; the target is `15%` or more for the pytest/coverage phase;
- preserve `.6` and monolithic serial modes as immediate rollback profiles.

**As-Built:** COMPLETE / NOT ADMITTED. On revision `5a85c0c9`, both profiles
executed the same `1,931`-file inventory
`sha256:313d6ec65a8b7088782fdbc8e2cfc20015c22729aa184602b6a128d5a86521e2`
and produced identical JUnit and coverage results: `25,331` tests, `210`
skips, zero failures/errors, `96.0052%` statement coverage, and `94.7284%`
branch coverage. The `.6` profile completed in `3,116.447s`; the `.7`
candidate completed in `3,075.196s`, an improvement of only `1.32%` against
the required `10%`. The mixed phase increased from `1,736.598s` to
`2,180.273s` because repository work occupied one of the two workers before
the long owner lanes. The candidate remains opt-in, the canonical default
remains `.6`, and `.7.6` is blocked pending an explicit scheduling-boundary
decision. Evidence is documented in
[`mybee_phase1_w80_ca00i7_5_same_revision_parity_performance_admission.md`](../../slices/mybee_phase1_w80_ca00i7_5_same_revision_parity_performance_admission.md).

### W80-CA00I.7.5A - Owner-Preserved Post-Owner Dual-Lane Reconciliation

- preserve the proven `.6` two-worker owner-service phase unchanged;
- start serial-integration and repository-concurrent together only after every
  owner lane passes;
- retain exactly two active pytest processes and isolated run/lane artifacts;
- start repository-protected work only after both post-owner lanes pass;
- preserve exact inventory, coverage, JUnit, rollback, and fail-closed resource
  admission;
- repeat `.7.5` same-revision comparison before `.7.6` promotion.

**As-Built:** COMPLETE / NOT ADMITTED. The corrected profile preserves
the `.6` owner phase, runs integration and repository-concurrent as an isolated
post-owner dual lane, and starts protected work only after both pass. Focused
tests and the full inventory admission pass. On exact revision `31e0f28f`, the
baseline completed in `3,417.109s` and the corrected candidate in `3,149.174s`,
an improvement of `7.84%` against the required `10%`. Inventory, JUnit, and
coverage were identical. Concurrent integration/repository execution increased
their durations from `811.347s`/`535.822s` to
`1,042.495s`/`711.005s`, leaving the corrected candidate approximately `74s`
short of admission. The initial `.7.3` implementation and both performance
failure records remain available for rollback and audit. Evidence is documented in
[`mybee_phase1_w80_ca00i7_5a_owner_preserved_post_owner_dual_lane.md`](../../slices/mybee_phase1_w80_ca00i7_5a_owner_preserved_post_owner_dual_lane.md).

### W80-CA00I.7.5B - Bounded Warm-up Post-Owner Capacity Admission

- start the complete integration lane first and preserve its startup capacity;
- wait a bounded, evidence-recorded warm-up window before admitting
  repository-concurrent work;
- bypass overlap when integration finishes or fails during warm-up;
- keep the warm-up configurable but fail closed outside `0..600s`;
- retain the two-process maximum, exact inventory, protected ordering, and
  rollback profile;
- repeat the same-revision performance comparison before `.7.6` promotion.

**As-Built:** COMPLETE / NOT ADMITTED. The default candidate warm-up is
`180s` and can be overridden with
`NEX_QUALITY_GATE_POST_OWNER_WARMUP_SECONDS`. Evidence records configured and
elapsed warm-up, repository start reason, and whether overlap was admitted. On
exact revision `d27c6cd8`, the baseline completed in `3,529.723s` and the
warm-up candidate in `3,236.750s`, an improvement of `8.30%` against the
required `10%`. Inventory, JUnit, and coverage were identical. The `180s`
warm-up elapsed exactly and admitted overlap, but integration remained
`1,040.795s` and repository increased to `756.418s`; the intended contention
relief was insufficient. Focused and live evidence is documented in
[`mybee_phase1_w80_ca00i7_5b_bounded_warmup_capacity_admission.md`](../../slices/mybee_phase1_w80_ca00i7_5b_bounded_warmup_capacity_admission.md).

### W80-CA00I.7.5C - 300-Second Warm-up Capacity Characterization

- use the admitted environment override without changing source or the
  canonical default;
- execute one complete candidate at `300s` warm-up;
- compare phase balance, parity, and indicative wall time with `.7.5B`;
- treat the result as characterization rather than admission because its
  revision differs from the prior baseline receipt;
- decide whether to freeze `300s` and repeat a fresh exact-head admission.

**As-Built:** COMPLETE / CHARACTERIZATION ONLY. The candidate completed in
`3,205.411s`, an indicative `9.19%` improvement versus the preceding
`3,529.723s` baseline and approximately `31s` faster than the `180s` candidate.
Integration completed in `1,005.100s`; repository-concurrent took `702.149s`
after a verified `300s` warm-up, so both effective completion times converged
near `1,005s`. JUnit and coverage matched the preceding receipt. This result is
promising but remains below `10%` and is not an exact-head admission. Evidence
is documented in
[`mybee_phase1_w80_ca00i7_5c_300_second_capacity_characterization.md`](../../slices/mybee_phase1_w80_ca00i7_5c_300_second_capacity_characterization.md).

### W80-CA00I.7.5D - 300-Second Default Freeze and Exact-Head Admission

- freeze the candidate default warm-up at `300s` while preserving the
  `0..600s` override and rollback contract;
- add a focused default-value contract test;
- commit one immutable revision before performance execution;
- run fresh `ca00i6` and `ca00i7` profiles on that exact revision;
- require identical inventory, JUnit, and coverage plus at least `10%`
  wall-time improvement;
- stop further timing tuning and retain `ca00i6` if the final candidate fails.

**As-Built:** COMPLETE / ADMITTED. On exact revision `3726cdce`, both profiles
used inventory digest
`sha256:135b1305b573f0ec0a00bf670ef044224966c55cb24c46bb8f498378de8aa92b`
and produced identical JUnit and coverage results: `25,340` tests, `210` skips,
zero failures/errors, `96.005230%` statement coverage, and `94.723284%` branch
coverage. The `.6` baseline completed in `3,811.425s`; the frozen `300s`
candidate completed in `3,200.886s`, a `16.0187%` improvement that exceeds the
required `10%`. The candidate recorded exactly `300.0s` elapsed warm-up,
`WARMUP_ELAPSED` repository admission, overlap enabled, and two maximum active
workers. The post-owner critical path fell from serial `1,489.420s` to
overlapped `1,063.629s`. No product code, DB migration, test selection,
threshold, or protected ordering changed. Focused and exact-head evidence is
documented in
[`mybee_phase1_w80_ca00i7_5d_300_second_default_exact_head_admission.md`](../../slices/mybee_phase1_w80_ca00i7_5d_300_second_default_exact_head_admission.md).

### W80-CA00I.7.6 - Exact-Head Full Gate and As-Built Closure

- run the canonical wrapper with no partial pytest selector;
- execute the unchanged serial protected and release tail;
- record exact-head timing, coverage, database identity, zero-residue, and
  rollback evidence;
- update the parent W80-CA00I As-Built status only after the complete Gate
  passes.

**Entry status:** READY. `.7.5D` supplied the exact-head admission receipt on
revision `3726cdce`. The canonical wrapper remains `.6` until this Slice
performs the explicit promotion, unchanged protected/release tail, and final
As-Built closure.

**Implementation status:** COMPLETE. The canonical shell, Python API, and CLI
defaults select `.7`; `.6` and monolithic serial remain explicit rollback
profiles. Focused and final evidence is documented in
[`mybee_phase1_w80_ca00i7_6_exact_head_full_gate_as_built_closure.md`](../../slices/mybee_phase1_w80_ca00i7_6_exact_head_full_gate_as_built_closure.md).

**As-Built:** COMPLETE / PASS. The canonical wrapper selected `.7` without an
override and completed with exit `0` on revision `fdbd223c`. The test phase ran
all `1,931` files in `3,026.465s`, with `25,340` tests, `210` skips, zero
failures/errors, `96.005230%` statement coverage, and `94.723284%` branch
coverage. The post-owner scheduler recorded exactly `300s` warm-up,
`WARMUP_ELAPSED`, overlap admitted, and two maximum workers. Contract, smoke,
deployment, production-readiness, and release-tail commands completed; opt-in
live/protected commands not enabled in the canonical environment remained
explicitly skipped. All lane evidence closed and no gate process remained.

## 7. Acceptance Matrix

| Case | Required result |
| --- | --- |
| Current repository-unowned inventory | Every path explicitly classified; zero unresolved |
| New `test_*.py` file | Fails preflight until explicitly owned/classified |
| One path in two classes | Fails preflight before pytest |
| Service-local historical test | Runs in exactly one owner lane |
| Read-only repository contract test | Eligible for repository-concurrent after resource audit |
| PostgreSQL mutation | Uses admitted test DB and runs in its owner lane or serial protected phase |
| Development DB detected in mutating test | Fails closed |
| Cross-service transaction | Runs in one complete integration lane; overlaps only manifest-admitted repository-concurrent tests |
| Docker/browser/provider/shared port | Runs serial protected |
| Maximum active pytest processes | Exactly bounded at `2` |
| AE start ordering | AE starts before every other owner-service job |
| Lane artifact paths | Unique and run-scoped |
| Inventory and JUnit totals | Equal to same-revision `.6` or serial baseline |
| Combined statement/branch coverage | Same-revision baseline maintained or improved; `>=96%` / `>=94%` |
| Protected phase after mixed failure | Does not start |
| Zero residue | PASS for test databases, processes, ports, and run-scoped artifacts |
| Performance admission | At least `10%` faster pytest/coverage phase; target `>=15%` |
| Rollback | `.6` two-lane and monolithic serial profiles remain runnable |

## 8. Expected Timing Envelope

The current owner work totals `2889.674s`, while serial repository work takes
`2081.499s`. With two active workers, the theoretical lower bound for their
combined work is approximately `2485.6s`, before the serial integration and
coverage closure. Adding the measured `265.346s` serial integration and
coverage closure gives an optimistic pytest-phase floor near `2751s`, compared
with the current `3865.802s`.

This suggests a potential reduction of approximately `18` minutes. It is not
an acceptance promise: source-tree coverage instrumentation, PostgreSQL I/O,
process startup, and job granularity can raise the observed time. The measured
same-revision admission result is authoritative.

## 9. Compatibility and Rollback

The following conceptual profiles remain available throughout implementation:

```text
W80-CA00I.7 bounded post-owner overlap profile = canonical default
W80-CA00I.6 two-lane owner-first profile       = immediate rollback
monolithic serial pytest/coverage profile      = final diagnostic fallback
```

The admitted `.7` profile is selected by default. Failure or nondeterminism can
restore `.6` through `NEX_QUALITY_GATE_FULL_PROFILE=ca00i6` without source or
database rollback. No product service, API, database migration, or deployment
topology depends on the admitted scheduler.

## 10. Non-Goals

W80-CA00I.7 does not:

- use development databases for regression isolation;
- increase Full Gate pytest concurrency above two;
- parallelize cross-service protected acceptance;
- skip historical closure, smoke, browser, live-provider, or PostgreSQL tests;
- lower coverage thresholds or accept partial inventory;
- infer safety solely from a filename or source-text keyword scan;
- change product runtime behavior, service APIs, migrations, or authority;
- optimize the post-pytest serial closure tail beyond recording its timing.

## 11. Stop Conditions

Implementation stops for a decision if:

- any repository test cannot be assigned one authoritative owner/risk class;
- a concurrent test mutates a shared database, port, process, or evidence path;
- a mutating test requires a development database;
- combined test or coverage totals differ without a tool-level explanation;
- two-process execution is slower than the admitted `.6` profile;
- scheduler changes make failures nondeterministic or suppress diagnostics;
- the serial integration/protected boundary must be weakened to meet the time
  target;
- either rollback profile stops reproducing the canonical Gate.

## 12. Closure Contract

```text
TEST INVENTORY                              = EXACTLY ONCE
CURRENT REPOSITORY-UNOWNED FILES            = EXPLICITLY RECONCILED
OWNER/RISK AUTHORITY                        = REVIEWED MANIFEST
FULL ACTIVE PYTEST PROCESS COUNT            = 2 MAXIMUM
AE OWNER START                              = FIRST
REPOSITORY-CONCURRENT START                 = SECOND WORKER
DEVELOPMENT DATABASE AS TEST TARGET         = FORBIDDEN
MUTATING DATABASE TARGET                    = ADMITTED NEX_*_TEST ONLY
CROSS-SERVICE / PROTECTED ACCEPTANCE        = SERIAL
COVERAGE AND JUNIT                          = RUN-SCOPED THEN COMBINED
STATEMENT / BRANCH THRESHOLDS               = UNCHANGED 96% / 94%
SAME-REVISION CORRECTNESS PARITY            = REQUIRED
PERFORMANCE IMPROVEMENT                     = >=10%, TARGET >=15%
W80-CA00I.6 ROLLBACK                        = REQUIRED
MONOLITHIC SERIAL ROLLBACK                  = REQUIRED
PRODUCT API / DB MIGRATION / RUNTIME CHANGE = NONE
```

W80-CA00I.7 is admitted. Repository ownership, mutable-resource risk,
test-database guards, exact-once execution, combined coverage, protected
closure, measured same-revision performance, canonical wrapper execution, and
rollback preservation passed together.
