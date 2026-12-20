# W80-CA00Y-A.2 Append-Only History Migration And DB Protection

**Status:** CLOSED

**Date:** 2026-12-20

## Scope

This Slice adds the typed organization history persistence foundation without
changing any current organization writer. Writer integration and baseline
backfill remain owned by `W80-CA00Y-A.3` and `.4` respectively.

## Delivered

- Added EOS migration `2579_eos_organization_history`.
- Added three typed append-only tables:
  - `eos_org_unit_history`;
  - `eos_org_membership_history`; and
  - `eos_position_assignment_history`.
- Added source-version uniqueness, typed status/event constraints, temporal
  indexes, semantic-hash constraints, and Tenant-bound foreign keys.
- Added PostgreSQL UPDATE/DELETE rejection triggers for all three tables.
- Added common deterministic append/replay mechanics in
  `nex_eos.organization_history`.
- Added exact replay no-op and changed replay conflict behavior.
- Exported the typed tables, event sets, repository, and append helpers from
  `nex_eos`.

## Reuse Boundary

The implementation reuses the proven Project membership history mechanics:
semantic SHA-256, deterministic UUID identity, source-version replay identity,
LIVE/BACKFILL origin, completeness classification, and DB immutability. It does
not reuse Project roles, Project lifecycle, Project entitlement snapshots, or
`HISTORICAL_SELF` semantics.

## Verification

```text
focused organization history and existing organization regression:
42 passed

actual nex_eos_test PostgreSQL isolated-schema smoke:
1 passed

ruff check / format:
pass
```

The PostgreSQL smoke applied the complete dynamic migration inventory through
`2579`, appended one unit-history event, proved direct UPDATE rejection, reopened
the connection, verified the committed event, and removed the isolated schema.

## Decision

The persistence and database-immutability boundary is admitted.
`W80-CA00Y-A.3` may now connect all seven current organization writers to these
append helpers in the same EOS transactions.
