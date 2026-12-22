# W80-CA00Z-A.2 NeX-HR Service And Database Bootstrap

## Status

- Slice: `W80-CA00Z-A.2`
- Status: `CLOSED`
- Closed: `2026-12-22`

## Implementation

NeX-HR is now a canonical owner-service API on port `8109` with package
`nex_hr`, database environment `NEX_HR_DATABASE_URL`, signed service-token
admission, structured service logs, and migration readiness.

The owner migration chain starts at `2700` and contains only the bootstrap,
service-log, and retention authorities. Attendance domain tables are added by
their owning slices. A missing database, wrong identity, or missing migration
keeps readiness closed.

The current platform registry, endpoint resolver, test DB target, migration
runner, trust grants, runtime manifest, immutable OCI catalog, non-root
Containerfile target, canonical Compose service, and Traefik route include
NeX-HR. No worker or polling daemon was added.

## Verification

```text
pytest -q tests/test_nex_hr_mybee_w80_ca00za2_service_bootstrap.py
python scripts/quality/run_mybee_w80_ca00za1_owner_boundary_audit.py --summary
```

Actual PostgreSQL migration and backup/restore are protected acceptance items
and remain required by `W80-CA00Z-A.9`.
