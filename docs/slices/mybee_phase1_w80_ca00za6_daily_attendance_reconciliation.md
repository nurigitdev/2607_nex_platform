# W80-CA00Z-A.6 Daily Attendance Reconciliation

## Status

- Slice: `W80-CA00Z-A.6`
- Status: `CLOSED`
- Closed: `2026-12-22`

## Implementation

NeX-HR now reconciles calendar, effective schedule, immutable access events,
approved leave effects, approved attendance exceptions, and an EOS-issued
workforce authority receipt into one immutable daily revision. The revision
keeps presence, schedule, pay, capacity, and review dimensions separate so a
missing access event cannot silently become confirmed absence or payroll fact.

The evidence set and authority receipt are domain-separated and hash-bound.
Exact evidence replay returns the existing revision; late or corrected evidence
creates a new revision linked through `supersedes_revision_id`. Migration
`2706_hr_attendance_day_revision` protects every revision from update and delete
and enforces one revision per effective evidence set.

Only signed EOS service authority may reconcile a day. AE and EOS receive the
restricted current projection; raw access evidence remains owned by NeX-HR.
No payroll, Project allocation, or disciplinary decision is inferred by this
slice. Unresolved absence remains the explicit `ABSENCE_CANDIDATE` diagnostic.

## Verification

```text
pytest -q tests/test_nex_hr_mybee_w80_ca00za6_daily_reconciliation.py
pytest -q tests/test_nex_hr_mybee_w80_ca00za5_approval_effects.py
pytest -q tests/test_nex_hr_mybee_w80_ca00za4_attendance_events.py
```

Actual PostgreSQL migration, restart, and EOS-to-HR signed admission remain
protected `W80-CA00Z-A.9` acceptance items.
