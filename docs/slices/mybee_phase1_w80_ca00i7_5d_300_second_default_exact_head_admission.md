# W80-CA00I.7.5D 300-Second Default Freeze and Exact-Head Admission

## Status

IMPLEMENTED / EXACT-HEAD ADMISSION PENDING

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
