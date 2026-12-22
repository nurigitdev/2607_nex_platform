# W80-CA00Z-A.1 Source, Ownership, Privacy, And Deployment Reconciliation

## Status

- Slice: `W80-CA00Z-A.1`
- Status: `CLOSED`
- Parent: `W80-CA00Z-A`
- Closed: `2026-12-22`

## Decision

NeX-HR is admitted as the ninth canonical owner service and the attendance
system of record. The historical eight-owner inventories remain immutable. The
new boundary audit accepts the current `PRE_BOOTSTRAP` state and the complete
future `ACTIVE` state, while rejecting a partially promoted service.

The frozen owner identity is:

```text
service:       nex-hr
package:       nex_hr
port:          8109
database env:  NEX_HR_DATABASE_URL
principal:     nex_hr_user
dev database:  nex_hr_dev
test database: nex_hr_test
image:         nex-hr-runtime
```

Stage A admits one API process. A worker or daemon is not created until a
separate asynchronous lifecycle is proven.

## Product Boundaries

- NeX-HR owns calendars, schedules, immutable attendance evidence, leave and
  exception effects, daily results, period close, and monthly capacity.
- OA remains identity and current authorization authority.
- EOS remains employee-directory, organization-history, and approval-document
  authority.
- WC remains approval routing and durable delivery authority.
- AE remains the user facade; AG receives only redacted operations data.
- Direct cross-service table reads and raw HR storage in EOS are forbidden.
- Stage B receives a hash-bound capacity projection, never raw access events or
  leave reasons.

The four existing electronic-approval identities are preserved. Terminal
approval produces a typed NeX-HR effect; it does not mutate attendance state in
EOS.

## Reconciled Platform Contracts

The A.2 promotion must update the shared service registry, Python/test
ownership, owner database and migration lifecycle, signed trust and endpoints,
Compose/Traefik/OCI packaging, AG observability, quality/coverage lanes, and
electronic-approval effect delivery as one admitted release set.

Legacy S133 and CA00X eight-owner evidence is historical and must not be edited
to claim nine-owner coverage. New current-platform receipts will carry the
ninth owner explicitly.

## Verification

```text
python scripts/quality/run_mybee_w80_ca00za1_owner_boundary_audit.py --summary
pytest -q tests/test_platform_mybee_w80_ca00za1_owner_boundary.py
```

The audit is advancement-aware and fails closed on partial registration,
identity drift, privacy overlap, approval identity drift, or an incomplete
deployment reconciliation inventory.
