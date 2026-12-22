# W80-CA00Z-A.4 Immutable Access-Event Admission

## Status

- Slice: `W80-CA00Z-A.4`
- Status: `CLOSED`
- Closed: `2026-12-22`

## Implementation

NeX-HR now owns attendance-source admission, effective external-subject mapping,
immutable access events, and append-only quarantine evidence. A source binds an
exact signed caller principal, company, timezone, site, and authority reference.
The initial push client identity is `nex-hr-attendance-collector`; it is an OA
service principal, not a new owner-service process or polling daemon.

Exact source-event replay returns the existing event. Changed replay is rejected
and audited. Unknown employee mappings, caller mismatch, malformed direction,
and impossible future timestamps enter quarantine with a payload digest and no
attendance mutation. Late and out-of-order events remain admitted immutable
evidence with explicit flags; neither condition produces an attendance decision.

Migration `2704_hr_attendance_event_admission` protects sources, mappings,
events, and quarantine rows from UPDATE/DELETE. Restricted reads exclude the
external source identity and source digest. AG retention and outbound-token
contracts include NeX-HR without exposing raw attendance evidence.

## Verification

```text
pytest -q tests/test_nex_hr_mybee_w80_ca00za4_attendance_events.py
pytest -q tests/test_oa_service_principal_boundary.py
pytest -q tests/test_nex_ag_service_log_retention.py
```

Actual OA principal provisioning and PostgreSQL trigger execution remain part of
the protected `A.9` gate.
