# W80-CA00I.7.5D 300-Second Default Freeze and Exact-Head Admission

## Status

COMPLETE / ADMITTED

## Decision

W80-CA00I.7.5C showed that a `300s` warm-up balanced integration and repository
completion near `1,005s` and produced an indicative `9.19%` reduction. Because
that characterization used a later documentation revision than its baseline,
it could not serve as a promotion receipt.

This Slice freezes `300s` as the candidate default and requires one final
same-revision comparison. It does not lower the `10%` threshold or change the
canonical wrapper before admission.

## Implementation

```text
DEFAULT_POST_OWNER_WARMUP_SECONDS=300.0
NEX_QUALITY_GATE_POST_OWNER_WARMUP_SECONDS=optional override
allowed override range=0..600 seconds
```

- `ca00i6` remains the canonical default and immediate rollback.
- `ca00i7` uses the frozen `300s` default unless explicitly overridden.
- Integration completion/failure during warm-up still bypasses overlap.
- Repository-protected and closure work remains serial.
- Maximum active pytest processes remains two.

## Focused Verification

The focused contract must prove:

- default resolution returns exactly `300.0`;
- explicit override and fail-closed range validation remain intact;
- timed overlap and completion/failure bypass remain intact;
- full inventory has no missing or duplicate assignments.

## Admission Procedure

After implementation is committed:

1. run `ca00i6` with `max_parallel=2`;
2. run `ca00i7` with `max_parallel=2` and no warm-up override;
3. compare exact revision and inventory digest;
4. compare JUnit totals and zero failures/errors;
5. compare statement and branch coverage;
6. admit only when wall time improves by at least `10%`.

If the candidate fails, retain `ca00i6` and close further timing tuning. If it
passes, W80-CA00I.7.6 may perform the canonical exact-head Full Gate and
As-Built closure.

## Focused Result

```text
76 passed
```

Python compilation and the parallel/tiered quality-gate contract suites passed
with the `300.0` default assertion included.

## Exact-Head Admission Result

Both profiles ran on immutable revision
`3726cdce33f84ceb75fabe617f2b506c207c36bf` with inventory digest
`sha256:135b1305b573f0ec0a00bf670ef044224966c55cb24c46bb8f498378de8aa92b`.

| Evidence | `ca00i6` baseline | `ca00i7` candidate |
| --- | ---: | ---: |
| Full-test wall time | `3811.425s` | `3200.886s` |
| Owner phase | `2164.819s` | `2005.896s` |
| Integration | `850.190s` | `1043.173s` |
| Repository concurrent | `639.230s` | `763.626s` |
| Post-owner critical path | serial `1489.420s` | overlapped `1063.629s` |
| Repository protected | `109.612s` | `90.047s` |
| JUnit tests / skipped | `25340 / 210` | `25340 / 210` |
| JUnit failures / errors | `0 / 0` | `0 / 0` |
| Statement coverage | `96.005230%` | `96.005230%` |
| Branch coverage | `94.723284%` | `94.723284%` |

The candidate reduced wall time by `610.539s`, or `16.0187%`, and therefore
passed the required `10%` admission threshold. The owner phase contributed
`158.923s` of run-to-run improvement. Independently, the post-owner critical
path fell by `425.791s` even though each concurrent lane ran longer, proving
that the bounded overlap supplied the structural reduction.

The candidate evidence records:

```text
warmup_seconds=300.0
warmup_elapsed_seconds=300.0
repository_start_reason=WARMUP_ELAPSED
overlap_admitted=true
maximum_active_workers=2
```

No test selection, database identity, threshold, product runtime, or protected
ordering changed. `ca00i6` remains the canonical wrapper and immediate rollback
until W80-CA00I.7.6 performs the explicit promotion and final As-Built closure.
