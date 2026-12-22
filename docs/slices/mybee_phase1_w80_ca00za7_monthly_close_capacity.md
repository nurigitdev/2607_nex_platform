# W80-CA00Z-A.7 Monthly Close And Attendance Capacity

## Status

- Slice: `W80-CA00Z-A.7`
- Status: `CLOSED`
- Closed: `2026-12-22`

## Implementation

NeX-HR now previews and closes one company attendance period from the latest
immutable A.6 day revisions. The command binds an EOS roster receipt, fresh OA
period authority, released policy hash, and deterministic day-revision set.
Missing or unresolved employee-day evidence blocks close without mutation.

Close and per-employee capacity snapshots commit in one NeX-HR transaction.
Both authorities are append-only and database protected. An exact operation
replay returns the same close; correction starts with a reason-bound `REOPENED`
revision and a later close creates a new revision without editing prior facts.

The Stage-B handoff exposes only employee, period, capacity totals,
completeness, and evidence hashes. It excludes raw access events, access times,
leave reasons, and payroll amounts. Employee scope is bound by a fresh
authority receipt, and cross-scope reads fail closed.

No worker, queue, payroll calculation, or Project allocation engine was added.

## Verification

```text
pytest -q tests/test_nex_hr_mybee_w80_ca00za7_monthly_close.py
pytest -q tests/test_nex_hr_mybee_w80_ca00za6_daily_reconciliation.py
pytest -q tests/test_nex_hr_mybee_w80_ca00za2_service_bootstrap.py
```

Actual PostgreSQL concurrency/restart, backup/restore, and installed
cross-service admission remain protected `W80-CA00Z-A.9` acceptance items.
