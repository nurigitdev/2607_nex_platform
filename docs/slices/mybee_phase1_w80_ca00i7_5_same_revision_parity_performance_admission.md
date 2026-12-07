# W80-CA00I.7.5 Same-Revision Parity and Performance Admission

## Status

COMPLETE / CANDIDATE NOT ADMITTED

## Scope

This Slice compared the canonical W80-CA00I.6 two-lane profile and the
W80-CA00I.7 mixed profile on one immutable source revision. It changed no
product schema, migration, API, coverage threshold, or test selection.

## Exact-Head Baseline

- revision: `5a85c0c9`
- inventory digest:
  `sha256:313d6ec65a8b7088782fdbc8e2cfc20015c22729aa184602b6a128d5a86521e2`
- inventory: `1,931` test files
- maximum active pytest processes: `2`
- baseline profile: `ca00i6`
- candidate profile: `ca00i7`

## Correctness Parity

| Measure | `ca00i6` | `ca00i7` | Result |
| --- | ---: | ---: | --- |
| Test files | 1,931 | 1,931 | Equal |
| JUnit tests | 25,331 | 25,331 | Equal |
| Skipped | 210 | 210 | Equal |
| Failures | 0 | 0 | Equal |
| Errors | 0 | 0 | Equal |
| Covered statements | 239,292 / 249,249 | 239,292 / 249,249 | Equal |
| Statement coverage | 96.0052% | 96.0052% | Equal |
| Covered branches | 56,981 / 60,152 | 56,981 / 60,152 | Equal |
| Branch coverage | 94.7284% | 94.7284% | Equal |

The candidate preserved the exact test inventory, JUnit outcome, and coverage.
No correctness or coverage regression was observed.

## Timing Evidence

| Phase | `ca00i6` | `ca00i7` | Delta |
| --- | ---: | ---: | ---: |
| Owner/mixed phase | 1,736.598s | 2,180.273s | +443.675s |
| Serial integration | 752.301s | 777.188s | +24.887s |
| Repository-concurrent | 505.996s | included in mixed phase | -505.996s |
| Repository-protected | 82.153s | 80.146s | -2.007s |
| Full pytest/coverage phase | 3,116.447s | 3,075.196s | -41.251s |

Observed improvement:

```text
(3116.447 - 3075.196) / 3116.447 * 100 = 1.32%
```

The required admission threshold is `10%`, with a target of `15%`. The
candidate therefore fails performance admission despite full parity.

## Root Cause

The `.7` scheduler starts AE on worker A and repository-concurrent on worker B.
Repository execution took `640.2s` under contention. When it finished, long
owner lanes still remained; the observed duration hints also underestimated
AG (`332.706s` hint versus `839.1s` candidate execution). This delayed the
owner critical path enough to consume nearly all of the removed standalone
repository phase.

The same-revision measurements also show a structural limit: with exactly two
workers, moving the whole repository batch before remaining owner work adds it
to the shared owner workload. Merely refreshing duration hints can improve
packing, but is not sufficient evidence that the current topology can meet the
existing `10%` threshold.

## Decision

1. Keep `ca00i6` as the canonical default.
2. Keep `ca00i7` available only as an explicit experimental profile.
3. Do not lower statement or branch thresholds.
4. Do not weaken serial integration or protected-resource isolation merely to
   claim a timing pass.
5. Do not execute W80-CA00I.7.6 until an explicit scheduling-boundary decision
   is approved and same-revision admission is repeated.

## Evidence

- `reports/quality/parallel/w80-ca00i7-5-ca00i6-20261207/full-test-phase.json`
- `reports/quality/parallel/w80-ca00i7-5-ca00i7-20261207/full-test-phase.json`
- `reports/coverage/w80-ca00i7-5-ca00i6/coverage.json`
- `reports/coverage/w80-ca00i7-5-ca00i6/junit.xml`
- `reports/coverage/w80-ca00i7-5-ca00i7/coverage.json`
- `reports/coverage/w80-ca00i7-5-ca00i7/junit.xml`

## Recommended Next Decision

The strongest corrective option is to retain two active pytest processes but
restore the proven two-worker owner phase, then evaluate whether the admitted
repository-concurrent class may overlap only with serial integration. That is
a contract change because the current amendment requires integration to start
after the mixed phase. It must be approved before implementation. The other
options are to keep `.6`, permit a third process, or optimize the repository
test runtime itself; silently lowering the `10%` threshold is not recommended.

## Approved Follow-Up

The owner-preserved, post-owner dual-lane option was approved as
W80-CA00I.7.5A. Its implementation and repeated same-revision evidence are
tracked separately; this document remains the immutable record of the rejected
first candidate.
