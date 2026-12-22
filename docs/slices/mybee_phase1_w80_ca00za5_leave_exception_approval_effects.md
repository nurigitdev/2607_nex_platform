# W80-CA00Z-A.5 Leave And Attendance-Exception Effects

## Status

- Slice: `W80-CA00Z-A.5`
- Status: `CLOSED`
- Closed: `2026-12-22`

## Implementation

Existing electronic-approval identities now converge on one typed NeX-HR
post-approval effect boundary. EOS/WC must submit an `APPROVED`, revision-bound,
UTC-canonicalized authority receipt. NeX-HR verifies its domain-separated hash
before materializing a leave-balance event, attendance exception, or effective
schedule assignment.

The leave ledger is append-only and conserves available, reserved, used,
released, and adjusted minutes. A command that would make available, reserved,
or usable capacity negative fails closed. Attendance adjustments and direct-
attendance approvals create typed effective exceptions; they do not rewrite
access events. Flexible-schedule approvals reuse the A.3 assignment authority
and remain restart-safe through the deterministic child operation identity.

Migration `2705_hr_leave_exception_effect` protects receipt, leave, and
exception history at database level. Rejected or hash-mismatched receipts make
zero HR mutations, and exact operation replay returns the existing effect.

## Verification

```text
pytest -q tests/test_nex_hr_mybee_w80_ca00za5_approval_effects.py
pytest -q tests/test_nex_hr_mybee_w80_ca00za4_attendance_events.py
pytest -q tests/test_nex_hr_mybee_w80_ca00za3_work_authority.py
```

Actual EOS/WC approval delivery and ACK-loss replay remain protected `A.9`
acceptance items.
