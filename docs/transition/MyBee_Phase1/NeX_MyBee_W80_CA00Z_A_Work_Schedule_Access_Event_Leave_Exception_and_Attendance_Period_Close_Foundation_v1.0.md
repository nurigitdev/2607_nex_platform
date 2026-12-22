# NeX MyBee W80-CA00Z-A Work Schedule, Access Event, Leave, Exception, and Attendance Period-Close Foundation v1.0

## 1. Status And Authority

- Controlled amendment: `W80-CA00Z-A`
- Status: `DESIGN_CLOSED_IMPLEMENTATION_REQUIRED`
- Decision date: `2026-12-22`
- Repository: `nurigitdev/2607_nex_platform`
- Runtime code changes by this document: none
- Required successor stages:
  - `W80-CA00Z-B`: PM actual-effort input, employee monthly capacity control,
    and group-leader approval
  - `W80-CA00Z-C`: approved attendance, payroll Posting, and Project labor-cost
    allocation integration

This amendment establishes the attendance authority required before Project
actual effort and payroll allocation can become a complete product flow. It does
not calculate payroll, collect Project effort, allocate labor cost, or change the
existing W60 management-allocation result.

## 2. Product Goal

The platform must produce a trusted, privacy-preserving monthly attendance
capacity for every admitted employee. The result must reconcile:

- legal-entity work calendars and holidays;
- effective work-schedule assignments, including flexible schedules;
- immutable entrance and exit evidence;
- approved annual leave, summer leave, and other leave classes;
- approved direct-to-site, business-trip, remote-work, and missing-punch
  exceptions;
- reviewed absence candidates and confirmed unpaid absence;
- effective organization and employment intervals; and
- a restart-safe monthly close revision.

The closed output is a hash-bound `MonthlyAttendanceCapacitySnapshot`. Stage B
may use that snapshot as an upper-bound and reconciliation authority for Project
effort. It must not receive raw access events, leave reasons, medical details, or
other private HR evidence.

## 3. Source-Backed Current State

| Boundary | Current source state | CA00Z-A decision |
|---|---|---|
| identity and sessions | OA owns active identity, account/session state, Role/Group authority, suspension, and revocation | retain OA as authorization SoR; NeX-HR never issues identity authority |
| employee directory | EOS has current employee number, display name, organization reference, position, contact data, and status | consume an admitted employee reference; do not turn the EOS profile into an attendance table |
| organization history | EOS owns append-only organization, membership, and leadership history from `W80-CA00Y-A` | reuse effective organization and current manager resolution; historical leadership never revives access |
| electronic approval | EOS/WC support immutable non-financial approval documents and approval-line routing | reuse the approval shell and WC workflow; approved documents do not themselves become attendance truth |
| catalog identities | `HR.LEAVE.REQUEST`, `HR.ATTENDANCE.ADJUST`, `HR.DIRECT_ATTENDANCE.REQUEST`, and `HR.FLEXIBLE_SCHEDULE.REQUEST` exist in the catalog inventory | retain stable identities and activate only after a typed NeX-HR post-approval effect exists |
| Project workforce plan | EOS owns approved Project WorkAssignments and planned Man-Day without private payroll | Stage A does not read or mutate Project WorkAssignment |
| payroll/labor bridge | EOS expects an external HR/payroll authority and stores only privacy-preserving PayrollPostingEvidence and LaborEffortSnapshot | preserve the boundary; raw attendance and employee-level leave do not enter EOS allocation tables |
| access evidence | no owner service, immutable source event store, or admitted device adapter exists | add a signed, idempotent NeX-HR ingestion contract and immutable event authority |
| calendar and schedule | no company calendar, flexible-schedule policy, or employee schedule assignment SoR exists | add effective-dated policy, release, and assignment authorities |
| leave authority | generic approval documents exist, but no leave balance/usage ledger or approved downstream effect exists | add typed leave reservation, usage, cancellation, and balance-event authorities |
| day result and close | no deterministic daily reconciliation or monthly attendance close exists | add revisioned day results and append-only monthly close/correction lineage |

There is no `nex-hr` owner service, database, migration inventory, image, or
Compose topology in the current repository. Implementation must not hide these
facts inside EOS, AE, or a Playwright runner.

## 4. Owner-Service Decision

### W80-CA00Z-A-ADR-01: Introduce NeX-HR As The Attendance SoR

`NeX-HR` is the logical and deployable owner service for work calendars,
schedules, access evidence, leave usage, attendance exceptions, daily attendance
results, and period close.

This separate owner boundary is justified by:

- employee-level privacy and restricted retention;
- immutable external-device evidence;
- effective-dated schedule and leave policy;
- corrections that remain independent of GL and Project allocation;
- a distinct monthly close and restart lifecycle; and
- future payroll consumption without making EOS an HR database.

Implementation therefore requires:

- owner-scoped `nex_hr_dev` and `nex_hr_test` PostgreSQL databases and a dedicated
  runtime principal;
- a migration chain owned only by NeX-HR;
- a non-root OCI image and canonical Compose service;
- signed service trust with OA, EOS, WC, AE, and AG; and
- owner-specific readiness, backup, restoration, logs, metrics, and Full Gate
  ownership.

No other service may read NeX-HR tables directly. Integration uses signed,
tenant-bound APIs, typed outbox effects, and hash-bound receipts.

## 5. Canonical Product Operations

Canonical operations follow `<DOMAIN>.<BUSINESS_OBJECT>.<ACTION>`.

| Operation | Class | Meaning |
|---|---|---|
| `HR.WORK_CALENDAR.RELEASE` | governed WRITE | release a legal-entity calendar revision |
| `HR.WORK_CALENDAR.GET` | protected READ | read one effective calendar revision |
| `HR.WORK_SCHEDULE.RELEASE` | governed WRITE | release a schedule-policy revision |
| `HR.WORK_SCHEDULE.ASSIGN` | governed WRITE | assign an effective schedule to one employee |
| `HR.WORK_SCHEDULE.GET` | protected READ | resolve an employee schedule at an admitted date |
| `HR.ATTENDANCE_EVENT.INGEST` | service WRITE | admit one immutable external attendance event |
| `HR.ATTENDANCE_EVENT.LIST` | restricted READ | read redacted employee evidence under HR authority |
| `HR.LEAVE.REQUEST` | human approval WRITE | retain the existing document identity and create typed downstream leave intent |
| `HR.LEAVE.BALANCE_GET` | protected READ | read an employee's authorized leave balance projection |
| `HR.ATTENDANCE.ADJUST` | human approval WRITE | request a missing-punch or attendance correction |
| `HR.DIRECT_ATTENDANCE.REQUEST` | human approval WRITE | request direct-to-site or approved offsite attendance |
| `HR.FLEXIBLE_SCHEDULE.REQUEST` | human approval WRITE | request an effective flexible-schedule assignment |
| `HR.ATTENDANCE_DAY.RECONCILE` | deterministic WRITE | derive a day-result revision from admitted evidence |
| `HR.ATTENDANCE_PERIOD.PREVIEW_CLOSE` | protected READ | preview unresolved exceptions and capacity totals |
| `HR.ATTENDANCE_PERIOD.CLOSE` | governed WRITE | close one company/month revision |
| `HR.ATTENDANCE_PERIOD.REOPEN` | governed WRITE | create a correction revision without editing history |
| `HR.ATTENDANCE_CAPACITY.GET` | protected READ | return a privacy-filtered monthly capacity snapshot |

The existing electronic-approval operation identities remain stable. Their WC
approval receipt is input evidence for a NeX-HR domain command, not permission
for EOS to mutate attendance state.

## 6. Persistence Authorities

Physical names may be finalized after migration inventory admission, but the
following logical authorities are mandatory.

| Logical authority | Required semantics |
|---|---|
| `WorkCalendarRelease` | tenant, company, timezone, year, revision, workday/holiday definitions, policy hash, effective range, approval proof |
| `WorkSchedulePolicy` | schedule kind, required minutes, start/end window, core time, break policy, overnight rule, revision, effective range |
| `EmployeeScheduleAssignment` | employee reference, policy revision, effective interval, source approval, immutable assignment hash |
| `AttendanceEvent` | source system, device/site reference, source event identity, employee reference, occurred-at with offset, event direction/type, received-at, source digest |
| `LeaveBalanceEvent` | leave class, credit/debit/reservation/release, quantity, effective date, source authority, prior-event reference, semantic hash |
| `AttendanceException` | direct-to-site, business trip, remote work, missing punch, correction, or other admitted type; effective interval and approval proof |
| `AttendanceDayRevision` | employee/date, schedule/calendar refs, evidence set hash, derived status dimensions, recognized minutes, exception refs, revision and supersession |
| `AttendancePeriodClose` | tenant, company, period, close revision, roster/calendar/schedule/evidence hashes, unresolved count, approver, closed-at, supersession |
| `MonthlyAttendanceCapacitySnapshot` | employee, period, regular capacity, recognized work, paid/non-paid absence, offsite work, overtime separation, non-Project classifications, privacy and completeness metadata |

Raw events and approved historical revisions are append-only. Current views may
be projections, but a projection update and its immutable history record must
commit atomically. Database triggers reject UPDATE/DELETE on immutable evidence,
close revisions, and approved balance events.

## 7. Calendar And Schedule Contract

### 7.1 Company calendar

The company calendar is scoped by Tenant, legal entity, timezone, and year. It
distinguishes ordinary workdays, weekends, public/company holidays, and explicit
company closure days. Legal or company policy is versioned data, not hardcoded in
product source.

### 7.2 Employee schedule

Every attendance day resolves exactly one effective schedule assignment. The
initial schedule kinds are:

```text
STANDARD
FLEXIBLE
SHIFT
```

`FLEXIBLE` records an approved start window, required minutes, core time where
admitted, break policy, and effective interval. Overnight work is assigned to a
deterministic business date under the released policy. Overlapping effective
assignments fail closed.

An absent schedule does not authorize the runtime to guess a default. A Tenant
may configure one approved company default, and the resolver must bind its exact
revision to the result.

## 8. Access-Event Admission

Entrance and exit events are evidence, not final attendance decisions.

Admission requires:

1. signed service identity and `hr:attendance-event:ingest` authority;
2. exact Tenant, company, source system, and source event identity;
3. employee resolution through an admitted server-side identity mapping;
4. timezone-aware occurrence time and separately recorded receipt time;
5. a stable source digest and idempotency identity; and
6. quarantine for unknown employees, invalid directions, impossible timestamps,
   or semantic replay conflicts.

Exact replay returns the existing event. The same source identity with different
semantics is rejected and audited. Late and out-of-order events append evidence
and may produce a new day-result revision; they never rewrite the original
event.

The default integration is a signed push API. A vendor-specific polling daemon,
biometric template storage, device administration, or physical access control is
not admitted by Stage A and requires a separate adapter review.

## 9. Leave And Exception Contract

### 9.1 Leave classes

Initial policy-admitted classes may include:

```text
ANNUAL_LEAVE
HALF_DAY_LEAVE
HOURLY_LEAVE
SUMMER_LEAVE
CONGRATULATORY_LEAVE
UNPAID_LEAVE
OTHER_POLICY_LEAVE
```

The list is versioned Tenant policy. Stage A supports an approved opening
balance, manual/external credit, reservation, approved usage, cancellation, and
adjustment ledger. It does not encode statutory leave-accrual formulas in product
source.

### 9.2 Attendance exceptions

Initial exception kinds are:

```text
DIRECT_TO_SITE
BUSINESS_TRIP
OFFSITE_WORK
REMOTE_WORK
MISSING_IN
MISSING_OUT
DEVICE_FAILURE
ATTENDANCE_CORRECTION
```

Direct-to-site, business trip, offsite work, and approved remote work may support
recognized work without an entrance event. Leave reduces Project-claimable
capacity according to policy but does not silently erase paid labor cost. Missing
evidence remains unresolved until an approved exception or HR decision exists.

## 10. Daily Reconciliation

Daily reconciliation combines only admitted evidence:

```text
calendar revision
+ schedule assignment revision
+ access-event set
+ approved leave events
+ approved attendance exceptions
+ effective employment and organization interval
-> AttendanceDayRevision
```

One status enum is insufficient. The result keeps separate dimensions:

- presence evidence: onsite, approved offsite, no evidence, or incomplete;
- schedule result: on time, late candidate, early-leave candidate, or not
  applicable;
- pay classification: paid work, paid leave, unpaid, or unresolved;
- capacity classification: Project-claimable, non-Project paid, unavailable, or
  separately approved overtime; and
- review state: automatic, employee-confirmed, manager-reviewed, HR-confirmed,
  or unresolved.

No access event must immediately create an `UNEXCUSED_ABSENCE` decision. The
safe progression is:

```text
NO_EVIDENCE or INCOMPLETE_EVIDENCE
  -> ABSENCE_CANDIDATE
  -> employee explanation / exception review
  -> HR-confirmed absence or corrected recognized work
```

Every derived result binds its complete evidence-set hash. Reconciliation is
deterministic and safe to replay after restart.

## 11. Approval And Authority

Attendance approval is separate from Stage-B Project-effort approval.

| Action | Primary actor | Final authority |
|---|---|---|
| self leave or schedule request | employee | organization approval plus policy-required HR consent |
| direct-to-site or missing-punch request | employee | current direct manager and, where policy requires, HR |
| access-event ingestion | admitted device/collector service | NeX-HR admission policy |
| day-result correction | employee or HR operator | current manager/HR according to policy |
| attendance period close | HR operator | `hr:attendance-period:close` plus fresh company scope |
| period reopen/correction | HR operator | separate `hr:attendance-period:reopen` authority and reason |

Current OA authority is checked at every decision. EOS organization history may
prove who belonged to an organization at the observation time, but a historical
manager cannot use that evidence as current approval authority.

Representative OA actions are:

```text
hr:calendar:manage
hr:schedule:manage
hr:attendance-event:ingest
hr:attendance:self:read
hr:attendance:team:read
hr:attendance:review
hr:attendance-period:close
hr:attendance-period:reopen
hr:leave:request
hr:leave:manage
```

## 12. Monthly Close And Capacity Snapshot

The attendance period lifecycle is:

```text
OPEN
  -> REVIEW
  -> READY_TO_CLOSE
  -> CLOSED
  -> SUPERSEDED_BY_CORRECTION (when a later approved revision exists)
```

Close is blocked when required employees have unresolved evidence, overlapping
schedules, incomplete calendar coverage, ambiguous organization identity, or an
unreconciled approved leave/exception effect.

The close operation freezes:

- admitted employee roster and employment interval digest;
- calendar and schedule revision digests;
- daily-result revision set hash;
- leave and exception authority hashes;
- unresolved/suppressed counts;
- close policy and current approver authority; and
- deterministic monthly totals.

A correction after close creates a new close revision and supersession lineage.
It never edits the prior close or silently rewrites a closed-period Project P&L.

The capacity snapshot separates at least:

```text
scheduled_regular_minutes
recognized_regular_work_minutes
project_claimable_minutes
paid_non_project_minutes
paid_leave_minutes
unpaid_absence_minutes
approved_overtime_minutes
unresolved_minutes
```

Stage B may convert admitted minutes to Man-Day using the exact released policy.
It may not derive capacity from raw entrance duration or merge overtime with base
salary effort without a component-specific policy.

## 13. Privacy And Projection

### 13.1 Access matrix

- Employee: own schedule, events, leave balance, day results, requests, and
  monthly close summary.
- Direct manager: authorized current-team review and exception status; no medical
  details or leave reason beyond the approved policy projection.
- Group leader: aggregate capacity required by Stage B; no raw device history or
  private leave reason unless separately authorized as HR.
- Project PM: only the employee-period capacity bound required to validate a
  Project effort claim; no attendance reason, access time, or other Project
  detail.
- HR operator: restricted employee-level evidence and close controls.
- Payroll consumer: signed monthly pay-impact summary and approved snapshot
  reference, not unrestricted raw events.
- Tenant administrator: configuration and Tenant-safe operational status, not
  employee attendance content by default.
- Platform administrator: service health and redacted operations only; no
  automatic cross-Tenant HR data access.

### 13.2 Data minimization

Ordinary logs and AG projections exclude raw access timestamps, leave reasons,
contact data, document bodies, and employee-level capacity values. Restricted
evidence records use opaque references and digests. Retention and destruction are
versioned policy and require a separate legal/HR review; they are not hardcoded
by this amendment.

## 14. Existing Electronic-Approval Integration

The W80-CA00J document aggregate remains the user-authored and WC-approved
request envelope. NeX-HR consumes an authenticated typed effect after terminal
approval:

```text
ElectronicApprovalDocument revision
+ WC final approval proof
+ current OA authority
+ NeX-HR policy resolution
-> typed HR domain record or typed rejection
```

Approval alone does not guarantee materialization. An expired employee, stale
schedule policy, insufficient leave balance, overlapping effective assignment,
or semantic conflict fails closed and leaves an auditable pending/failed effect.
Exact replay returns the same NeX-HR result.

No second document, approval case, or WC queue is introduced. Delivery reuses
the existing EOS outbox and WC event-delivery pattern.

## 15. Downstream Boundaries

### 15.1 Stage B handoff

`W80-CA00Z-B` may consume only:

- employee and period identity;
- `project_claimable_minutes` and separately classified overtime;
- approved non-Project capacity classes needed for reconciliation;
- snapshot revision, completeness, policy, and evidence hashes; and
- effective organization/group approval routing references.

It must not consume raw access events, private leave reasons, or payroll amounts.

### 15.2 Stage C handoff

`W80-CA00Z-C` may bind the approved Stage-B labor-effort snapshot to the existing
W60 PayrollPostingEvidence, AllocationPlan, payroll Project allocation, residual
policy, adjustment lineage, and Project P&L projector. It must not create a
second allocation engine or mutate PostedJournal truth.

## 16. Failure And Concurrency Rules

- Duplicate device delivery: exact replay, one event.
- Same source identity with changed semantics: conflict and quarantine.
- Late event after reconciliation: new day revision; prior revision retained.
- Late event after close: correction workflow and new close revision.
- Concurrent leave or schedule changes: optimistic version conflict.
- Concurrent period close: one winner; equivalent replay returns the same close.
- Suspended employee or revoked approver: deny before materialization.
- Cross-Tenant subject, document, or device reference: deny with zero mutation.
- OA, EOS, WC, or NeX-HR outage: durable pending delivery or explicit unavailable;
  never fabricate approval or attendance.
- Restart between approval receipt and effect materialization: replay the same
  operation identity without duplicate leave, exception, or close records.

## 17. Explicit Non-Goals

Stage A does not:

- calculate gross salary, deductions, withholding, tax, benefits, or net pay;
- create payslips, bank files, tax filings, or a PayrollRun;
- collect Project effort or approve PM-entered Man-Day;
- allocate payroll cost or change Project P&L;
- infer Project work from entrance duration;
- store biometric templates or administer physical access control;
- implement a vendor-specific device polling daemon;
- hardcode statutory leave accrual, overtime, holiday, or labor-law rules;
- expose raw events or leave reasons to PMs, ordinary managers, AG, or Tenant
  administrators;
- move OA identity, EOS organization history, WC approval, or EOS accounting
  ownership into NeX-HR; or
- use an LLM or remote model to decide attendance, authority, or payroll impact.

## 18. Acceptance Matrix

Implementation must prove at least:

1. company calendar and schedule release/replay/version conflict;
2. standard, flexible, and overnight schedule resolution;
3. exact duplicate, changed duplicate, late, and out-of-order access events;
4. annual, half-day, hourly, summer, and unpaid leave effects;
5. direct-to-site, business-trip, remote-work, missing-punch, and device-failure
   exceptions;
6. no-event candidate review before confirmed absence;
7. employee transfer and manager replacement using effective organization data;
8. current manager authorization and former-manager denial;
9. opening balance, reservation, usage, cancellation, and adjustment conservation;
10. deterministic day reconciliation and evidence-set hash replay;
11. month preview, unresolved blocking, close, concurrent close, reopen, and
    correction revision;
12. capacity totals and privacy-safe Stage-B projection;
13. employee self, manager, group leader, HR, payroll, Tenant Admin, and Platform
    Admin projection separation;
14. cross-Tenant, suspended employee, revoked authority, stale policy, malformed
    time, and ambiguous identity denial;
15. actual NeX-HR/OA/EOS/WC PostgreSQL restart and replay;
16. authenticated AE Web self-service and HR operator Playwright evidence;
17. canonical Compose, OCI, readiness, backup/restore, AG logs/metrics, and
    zero-residue acceptance; and
18. Repository Full Gate with no fixture or direct database mutation in installed
    acceptance.

Remote generation, embedding, and reranking providers are not required for the
Stage-A protected acceptance.

## 19. Recommended Implementation Slices

### W80-CA00Z-A.1: Source, Ownership, Privacy, And Deployment Reconciliation

- freeze NeX-HR ownership, databases, trust, package, topology, OA actions, and
  retention-policy boundary;
- reconcile existing electronic-approval types and post-approval effects.

### W80-CA00Z-A.2: NeX-HR Service And Database Bootstrap

- add service skeleton, migration admission, health/readiness, structured logs,
  signed trust, non-root image, and canonical configuration;
- prove owner database identity and fail-closed startup.

### W80-CA00Z-A.3: Work Calendar And Schedule Authority

- implement calendar/schedule release, effective assignment, overlap rejection,
  timezone, flexible, and overnight policies.

### W80-CA00Z-A.4: Immutable Access-Event Admission

- implement signed push ingestion, source mapping, idempotency, quarantine, late
  arrival, and append-only DB protection.

### W80-CA00Z-A.5: Leave And Attendance-Exception Effects

- activate typed leave, attendance-adjustment, direct-attendance, and flexible-
  schedule effects from existing electronic approvals;
- add leave balance-event conservation and replay.

### W80-CA00Z-A.6: Deterministic Daily Attendance Reconciliation

- implement multidimensional day results, candidate absence, correction
  revision, evidence hashes, and privacy projections.

### W80-CA00Z-A.7: Monthly Close And Attendance Capacity Snapshot

- implement preview, unresolved gate, close/reopen revision, capacity totals,
  Stage-B handoff, and restart-safe replay.

### W80-CA00Z-A.8: AE Web Self-Service And HR Operations

- add employee attendance/leave views, manager review, HR close workspace,
  pagination, Korean date/time presentation, and role-specific navigation.

### W80-CA00Z-A.9: Protected Installed Acceptance And Stage-B Entry

- run actual PostgreSQL, electronic-approval effect, restart/replay, privacy,
  cross-Tenant, Playwright, Compose/OCI, backup/restore, zero-residue, and
  Repository Full Gate;
- issue an explicit allow/block decision for `W80-CA00Z-B`.

## 20. Entry And Exit Decision

`W80-CA00Z-A` implementation may start only after the NeX-HR database/runtime
principal and packaging boundary are admitted. The implementation is complete
when immutable attendance evidence, approved leave/exception effects,
deterministic daily results, and a revisioned monthly capacity snapshot pass the
protected acceptance matrix.

Only then may `W80-CA00Z-B` make PM-entered Project effort subject to the closed
employee-period capacity. Stage B and Stage C must preserve the existing W60
privacy, one-recognition-path, append-only adjustment, and Project P&L
conservation contracts.

