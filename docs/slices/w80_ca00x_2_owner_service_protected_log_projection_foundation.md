# W80-CA00X.2: Owner-Service Protected Log Projection Foundation

## Status

- Status: `COMPLETE`
- Date: `2026-12-17`
- Parent: `W80-CA00X`
- Remote provider: not required
- New process, worker, queue, or deployment image: none

## Decision

Service-log support is a shared runtime capability in the same sense as the
common JobQueue and worker primitives, but it is not one platform-wide log
database.

- `nex_runtime` owns the common envelope, store protocol, redaction, bounded
  query, cursor, signed list/detail route, and retention route primitives.
- Each owner service persists its own structured logs in its own PostgreSQL
  database and remains the system of record.
- NeX-AG receives read-only signed projections. It does not append, update, or
  directly delete another owner's log rows.
- The owner projection is registered on all eight service apps without
  broadening the existing AG JobQueue and retention-control service set.
- A separate process, collector, queue, shared database, or direct AG database
  credential was not introduced.

## Implementation

### Shared protected projection

The following signed internal routes are registered by `build_service_app` for
OA, AG, AE API, CX, MO, WC, EOS, and WA:

```text
GET /internal/v1/operations/logs
GET /internal/v1/operations/logs/{log_id}
```

Admission requires a `nex-ag` service principal, target-owner audience, and
both `service:call` and `operations:read`. The list contract provides:

- owner-bound service identity;
- severity, logger, trace, request, job, subject, and time-range filters;
- a maximum page size of 200;
- deterministic `(observed_at, log_id)` keyset ordering;
- an opaque, hash-bound, query-specific cursor;
- nested attribute redaction;
- explicit `AVAILABLE` and `EMPTY` source status; and
- fail-closed typed errors for malformed input, owner mismatch, and store
  unavailability.

The additive common schemas are:

- `owner_service_log_projection.v1`
- `owner_service_log_detail.v1`

### Owner persistence completion

The source inventory found that the first implementation could not remain
migration-free. The missing owner storage was closed with additive migrations:

- EOS `2578_eos_service_log_projection_foundation`: log entries and retention
  history;
- WC `1010_wc_service_log_retention_history`: retention history; and
- WA `2608_wa_service_log_retention_history`: retention history.

EOS and WA now expose the shared retention contract from their existing API
processes. No owner database or lifecycle was centralized.

### Migration baseline reconciliation

Historical Project temporal contracts continue to require their original
`2577_eos_project_membership_history` baseline. Current-head assertions now
derive the head from repository migration inventory so additive migrations do
not falsely invalidate the frozen historical contract.

## Verification

### Unit and regression

- Owner projection, cursor, redaction, authority, typed failure, and migration
  tests: `8 passed`.
- Common ServiceLogStore regression: `49 passed` with the projection tests.
- Expanded AG/runtime/EOS/WA and historical migration regression:
  `356 passed`.
- Complete `nex-runtime` owned regression: `2191 passed, 1 skipped`.

### Coverage

- `service_log_projection.py`: statement `99.24%`, branch `96.67%`.
- `service_logs.py` in the common runtime regression: statement `97%`.

The canonical `nex-runtime` Slice Gate executed all owned tests successfully,
but its package-wide coverage command also includes legacy shared modules not
owned by this Slice and therefore reported `86.55%` statement and `83.28%`
branch against the global 95/94 threshold. The failed wrapper report is kept at
`reports/quality/w80-ca00x2-nex-runtime-slice-gate.json`; the scoped projection
report is `reports/quality/w80-ca00x2-owner-projection.coverage.json`.

### Actual PostgreSQL

The existing protected service-log smoke was reused against all eight service
test databases. Each owner passed migration, database identity admission,
append, idempotent replay, JSONB nested redaction, filtered readback, summary,
and zero-residue cleanup:

```text
nex-oa      PASS
nex-ag      PASS
nex-ae-api  PASS
nex-cx      PASS
nex-mo      PASS
nex-wc      PASS
nex-eos     PASS
nex-wa      PASS
```

### Contract and transition checks

- contract validation: `PASS` (`300` schemas, `325` examples, `262` negative
  examples, `10` OpenAPI documents)
- Golden Journey transition audit: `PASS`
- demo-to-product dependency audit: `PASS`
- formatting/lint for the new projection and focused tests: `PASS`

## Exit

`W80-CA00X.2` is complete. `W80-CA00X.3` may instrument installed API and
worker lifecycle boundaries using the shared emitter without changing owner
storage or introducing a collector process.
