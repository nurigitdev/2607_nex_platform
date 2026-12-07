# W80-CA00I.7.5C 300-Second Warm-up Capacity Characterization

## Status

COMPLETE / PROMISING / NOT AN ADMISSION RECEIPT

## Purpose

W80-CA00I.7.5B proved the bounded warm-up contract but reached only `8.30%`
wall-time improvement with a `180s` window. This Slice used the already admitted
runtime override to characterize a `300s` window without changing source or the
canonical default.

## Execution

```text
NEX_QUALITY_GATE_POST_OWNER_WARMUP_SECONDS=300
full_profile=ca00i7
max_parallel=2
```

- revision: `34b3da27`
- run: `w80-ca00i7-5c-warmup300-20261207`
- inventory: `1,931` files
- inventory digest:
  `sha256:19b0973dd2bd000e27bbcd5911a83ca2cf0e6026df7996c61eb19ce463bdd3ad`
- JUnit: `25,339` tests, `210` skipped, zero failures/errors
- statement coverage: `96.0052%`
- branch coverage: `94.7233%`

## Timing

| Measure | `180s` candidate | `300s` characterization |
| --- | ---: | ---: |
| Total | 3,236.750s | 3,205.411s |
| Owner phase | 2,064.919s | 2,043.222s |
| Warm-up | 180s | 300s |
| Integration | 1,040.795s | 1,005.100s |
| Repository-concurrent | 756.418s | 702.149s |
| Post-owner critical path | 1,040.797s | 1,005.102s |
| Repository-protected | 91.086s | 109.613s |

Against the preceding `3,529.723s` sequential baseline, the indicative
improvement is:

```text
(3529.723 - 3205.411) / 3529.723 * 100 = 9.19%
```

This is about `31s` faster than the `180s` candidate but remains approximately
`28.7s` short of the formal `10%` threshold.

## Capacity Finding

The `300s` window nearly balanced the two post-owner completion points:

```text
integration completion             = 1005.100s
repository effective completion    = 300.000s + 702.149s = 1002.149s
```

This indicates that materially longer warm-up windows are unlikely to produce
large additional gains: repository work would increasingly become the tail.
The remaining admission gap is of the same order as observed owner/protected
runtime variance, not a clear reason to weaken safety boundaries.

## Decision Boundary

This run is characterization only. It uses the same code and test content as
the preceding receipt, but its Git revision differs because the `.7.5B`
evidence documentation was committed afterward. It therefore cannot promote
`ca00i7` by itself.

The recommended next step, if the optimization is pursued, is
`W80-CA00I.7.5D: 300-Second Default Freeze and Exact-Head Admission`:

1. change the candidate default from `180s` to `300s`;
2. commit and freeze one exact revision;
3. execute fresh `ca00i6` and `ca00i7` runs on that revision;
4. require unchanged parity and the existing `10%` threshold;
5. otherwise retain `ca00i6` and stop further timing tuning.

## Evidence

- `reports/quality/parallel/w80-ca00i7-5c-warmup300-20261207/full-test-phase.json`
- `reports/quality/parallel/w80-ca00i7-5c-warmup300-20261207/post-owner-parallel.json`
- `reports/coverage/w80-ca00i7-5c-warmup300/coverage.json`
- `reports/coverage/w80-ca00i7-5c-warmup300/junit.xml`
