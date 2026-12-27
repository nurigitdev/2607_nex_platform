# W80-CA00Z-A.9G Governed HR Product Entry Closure

- Date: `2026-12-27`.
- Status: `IMPLEMENTED_INSTALLED_HISTORY_BLOCKED`.
- Parent: A.9 remains open; Stage B remains blocked until installed acceptance.
- Entry: `2e81d081`; prior Full Gate Python lanes pass, aggregate statement
  coverage is 95.967410% against the unchanged 96% floor.

## Decision

Reuse the existing HR work-authority, source/event and attendance stores;
EOS catalog definitions/activation and workforce authority; OA current scopes;
AE authenticated session facade; existing signed owner identities/processes.
No new queue, worker, table or business fixture is authorized by this closure.

## Product Commands

1. AE calendar release, schedule policy release and employee assignment commands
   call existing HR handlers with typed input and authenticated actor headers.
2. AE source registration, employee identity mapping and explicit operator event
   ingest converge on existing HR storage. Device service identity is never
   inferred from a browser payload or a test fixture.
3. HR resolves current COMPANY context through its authenticated EOS client.
   Employee-targeted commands additionally resolve the real target employee.
   Tenant/actor/authority receipts cannot be supplied by the caller. Company
   and timezone must match owner authority. Authorization precedes replay.
4. A stable command/actor/content reference occupies existing legacy setup
   authority-reference columns. It records explicit administrative release,
   not BUSINESS_FORMAL approval. No invented approval proof is accepted.
   Per-employee flexible-work/leave/correction approval remains the existing
   electronic-approval effect flow.
5. AE exposes typed HR definition publication and activation transitions; EOS
   owns catalog changes and revalidates current OA/company authority. Only
   existing typed HR effect handlers/operations are admitted. Existing template
   validation, real approval-policy resolution, version/CAS and one-active
   definition constraints remain mandatory. Catalog configuration is Tenant
   scope, not a fabricated company-specific catalog partition.
6. AE day reconciliation calls EOS. EOS checks fresh authority and forwards the
   typed selector to HR using its existing signed identity. HR independently
   revalidates workforce authority and retains EOS-only reconciliation.

## Authority And Compatibility

Use explicit per-operation scopes and a separately selected attendance setup
profile. Ordinary users, Platform/Tenant administrators and existing attendance
employee/manager/operator profiles gain no implicit configuration privilege.
Service grants are bounded to implemented actions; human authority is a
separate check. Revoke/inactive/unavailable, company mismatch, receipt injection
and changed-payload replay fail closed without business mutation.

Component compatibility is explicit and unavailable in installed profiles.
No static workforce receipt or owner-repository seeding may stand in for a
public product command. Preserve all versioned READ/deployment locks. New
reviewed contract admission and paired activation/rollback must be published
before an installed image is promoted. Old snapshots remain immutable.

## Execution And Acceptance

Proceed one boundary at a time: shared contracts and HR authority -> AE/EOS
catalog/day composition -> OA/trust/OpenAPI/admission -> default-profile negative
and replay coverage -> actual PostgreSQL -> installed commands/restart/browser
and complete two-lane Full Gate.

Keep HR owner floors 98% statement / 96% branch and repository floors 96% / 94%.
Add meaningful denied/malformed/conflict/retry tests; do not merge a separate
coverage run to relabel a failed canonical Full Gate. Actual cross-service
acceptance remains serial; focused mocked transports remain component tests.
Record screenshots only after real DOM assertions, numbered from `001_`.
No DGX request is needed for attendance configuration or approval commands.
No push is included in this task.

## Execution Update

Source, actual four-owner PostgreSQL and clean-source OCI are implemented.
Installed public setup/catalog/event commands succeed, but a newly provisioned
organization cannot prove the previous month's workforce: EOS returns
`404 HISTORICAL_ORGANIZATION_NOT_EFFECTIVE`. Do not backdate history rows or
change the installed clock to manufacture acceptance. The full business
journey remains blocked pending an explicit historical-foundation/admission
decision. See the Slice record for independent quality/packaging results.
The final Repository Full Gate passes at `55d8a970` with 96.02% statement and
94.24% branch; strict HR/actual PostgreSQL passes 678 cases at 99.72%/98.92%.
Neither result grants the separate parent installed attendance acceptance.
