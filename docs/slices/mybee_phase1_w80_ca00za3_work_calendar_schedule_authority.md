# W80-CA00Z-A.3 Work Calendar And Schedule Authority

## Status

- Slice: `W80-CA00Z-A.3`
- Status: `CLOSED`
- Closed: `2026-12-22`

## Implementation

NeX-HR now owns versioned company calendar releases, calendar-day facts,
work-schedule policies, and effective employee schedule assignments. All
commands carry a stable operation identity and a domain-separated semantic
hash. Exact replay returns the existing authority; changed replay, duplicate
revision, unknown timezone, invalid workday minutes, and overlapping employee
assignments fail closed.

Schedule kinds and effective policies are data, not Tenant or scenario branches.
The admitted initial kinds are `STANDARD`, `FLEXIBLE`, and `SHIFT`. Overnight
business-date attribution is bound to the released policy. An absent employee
assignment never falls back to a guessed schedule.

Migration `2703_hr_work_calendar_schedule` adds append-only database protection
for released calendar, day, policy, and assignment records plus a PostgreSQL
overlap trigger. Signed internal APIs admit only AE/EOS writes and
AE/EOS/WC reads with operation-specific scopes.

## Verification

```text
pytest -q tests/test_nex_hr_mybee_w80_ca00za3_work_authority.py
pytest -q tests/test_nex_hr_mybee_w80_ca00za2_service_bootstrap.py
```

Actual PostgreSQL trigger execution remains part of the protected `A.9` gate.
