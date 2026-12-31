# W80-CA00Z-A.9O Installed Platform Administration and HR Privacy Isolation Acceptance

- Date: `2026-12-31`.
- Status: `CLOSED_INSTALLED_ADMINISTRATIVE_HR_ISOLATION`; parent A.9 `NOT_GRANTED`; Stage B `BLOCK`.
- Scope: row 13's Platform/Tenant administrative HR isolation, not payroll,
  AG control/observation, DR, post-HR-commit ACK loss or full parent closure.

## Source-Backed Boundary

Stage A section 13.1 requires Platform service/operations authority to remain
separate from employee attendance access. OA's Platform grants are projected
into a server-derived session; AE administration capabilities independently
describe Platform and Tenant authority. HR public reads and commands require
their explicit HR scopes and owner context. Administrator titles are not HR
grants. No browser-supplied Tenant/subject selector becomes authority.

Reuse H.4/G public Tenant/foundation/organization/operator creation, independently
reviewed historical source, actual month close, owner/worker restart and cleanup.
Reuse only the original installer-root bootstrap (including its recorded
Platform grants) and invitation credential bootstrap exception. Do not seed
additional Platform grants, HR rights, positive receipts or business state.
The real Platform administrator logs into its existing `platform-home` context;
the actual public Tenant creation is its positive management control. The Tenant
administrator logs into the newly created business Tenant. The authorized HR
operator supplies a non-empty, owner-derived positive read control.

## Acceptance

1. Public provisioning, actual history approval and one complete employee-month
   produce real daily rows, a CLOSED month and capacity snapshot. Test inputs
   may supply dates/names only; SQL is SELECT-only outside the reused initial
   credential/root bootstrap and isolated-schema lifecycle.
2. Confirm fresh ACTIVE Platform/Tenant sessions, exact subject/Tenant binding,
   corresponding administrative capabilities and no implicit `hr:*` scopes.
3. Attempt implemented public HR context/SELF/roster/review/close-history and
   period/day command routes using valid selectors. Require typed denials, not
   404 from a missing route or 422 from a malformed request.
4. Forged query/header Tenant and subject hints cannot grant HR access. Neither
   administrative menu nor direct attendance URLs expose employee data.
   Platform management remains visible; Tenant management does not become
   Platform control. Capture consecutive `001_` screens.
5. Actual owner/worker restart preserves authorized HR views and administrative
   capability semantics; repeat all administrative HR refusals. SELECT-only
   row comparison proves denied commands/read controls add no HR revisions.
6. Reuse source rejection/correction/retirement, redacted DEBUG capture and nine
   database/runtime cleanup. Preserve older receipts and image source IDs.

No product service, schema, queue, worker, OA profile, API contract or permission
change is planned. Reuse admitted clean images only after complete image-context
equivalence and exact harness-byte binding; do not relabel an old image as HEAD.
HR coverage floors remain 98% statement /96% branch. Reuse an existing owner Gate
only at identical HR/shared/selected-test/quality bytes. DGX is unnecessary.
Commit/push are not implied by this implementation request.

## Separate Payroll Contract Gap

The same source audit finds no payroll human profile, pay-impact action/API or
signed payroll-specific result contract. `HR.ATTENDANCE_CAPACITY.GET` currently
returns project-capacity totals and snapshot hashes through an internal signed
service route. It is not the section 13.1 payroll consumer contract. Giving an
accounting approver HR administrator rights, fabricating a payroll role/receipt,
or renaming capacity output would not close that requirement.

Keep payroll acceptance OPEN. A separate source-backed design decision must
define payroll consumer identity/scope, company/employee/period authorization,
approved close reference and minimal pay-impact minute classes, source/signature
binding, reopen/staleness behavior and public/owner consumption before positive
payroll acceptance. Reuse the existing immutable close/snapshot storage and
owner/client infrastructure; do not build PayrollRun, salary/tax calculations or
new storage/queues merely to satisfy a test. Stage B/C are not activated here.

Source inventory: `services/nex-oa/nex_oa/human_authority_profiles.py` defines
attendance employee/manager/operator/administrator and HR-document profiles,
not a payroll consumer. `services/nex-hr/nex_hr/attendance_authority.py`'s
`MONTH_ACTIONS` has period preview/close/reopen and capacity read only.
`monthly_attendance_api.py` exposes the internal capacity resolve, while
`MonthlyAttendanceService.get_capacity()` in `monthly_attendance.py` returns
existing capacity totals and snapshot hashes. None supplies a payroll-specific
signed result or payroll authorization scope. These product files are unchanged.

## Implementation and Source Validation

The only new executable files are an external Python/Playwright acceptance
runner and its DB-free tests. Existing H.4 after-setup/after-restart hooks, G input
calendar/reconciliation/close, M projection keys, N SELECT-only observer and I.6
browser/login/capture utilities are reused; no shared helper was modified.
Product, API/schema, role/profile, migration, admission lock, queue and worker
bytes remain unchanged.

The new source guard compares every current canonical OCI context plus both
builders with the immutable image revision, including untracked context files.
It rejects any product/build-input drift and explicitly records different image
and harness revisions. The old image reports are neither rewritten nor promoted
as current HEAD. Runtime/test bytes are separately hash-bound.

DB-free tests exercise the actual AE administration/attendance/setup handlers:
both administrative scope sets receive the precise 403 on all twelve valid
requests, with no owner transport call. A forged header also fails with the
same explicit scope denial. Capability/session identity and privacy validators,
observer corruption, restart/row drift, image-context drift, guards and CLI
preservation branches pass. Mock tokens/NoContact clients are UNIT evidence only.

## Installed Attempts

R1: Tenant administrative scope/isolation and the real month close pass, then
Platform re-login fails `oacredentialnotverified`. The existing UI helper
deliberately ignores its Tenant argument: the installed Web runtime has already
switched its default from the Platform home to the business Tenant. This is not
an absent Platform grant or an HR permission defect. Preserve r1 FAIL, its eleven
partial screens and unchanged nine-DB/runtime cleanup.

R2: retain the installed runtime Tenant configuration. Reuse a normal UI-created
Tenant session, log out through the public AE API, then log in through that same
public API using only the existing Platform home Tenant, employee ID and actual
password. OA computes current scopes; no `scopes`, `requested_scopes`, roles,
browser config override, cookie injection or network mock is used. Reload the
real Web with its issued HttpOnly session and assert actual Platform capabilities.
The payload is also checked by AE's canonical credential-login normalizer.

Installed r2 result: `PASS`.

| Boundary | Actual evidence |
|---|---|
| Positive authority | Existing installer-root bootstrap and public Tenant creation; public Tenant/foundation/organization/operator creation; independent history approval and installed delivery |
| Platform context | ACTIVE `platform-home` actor, three Platform management/observe/control capabilities; no implicit HR or Tenant-admin capability; real Platform management screen |
| Tenant context | ACTIVE target-Tenant administrator, Tenant management capabilities, no Platform or HR rights; real Tenant management screen |
| HR positive control | Authorized operator reads a non-empty employee-month, persisted close and real preview; no payroll consumer is fabricated |
| Negative controls | Context SELF/TEAM/COMPANY, SELF, roster, review, close history, forged query, preview/close/reopen and reconcile: twelve precise 403s per actor; forged Tenant/subject header adds a thirteenth |
| UI boundary | Both administrator types lack attendance menu entries; direct self/operations URLs return to Workspace without employee content; the authorized management view remains usable |
| Restart | Actual owners/workers restart; fresh login/current capabilities and authorized HR projections match; both thirteen-denial matrices repeat, 52 refusals total |
| Owner integrity | 30 original daily revisions, one CLOSED row and one capacity snapshot unchanged; no denied command creates a revision or reopen; native/closed history guards remain valid |
| Existing recovery | Source rejection, independently approved correction, retirement and custodian revocation still pass |
| Cleanup | All nine public row/schema inventories unchanged; isolated schemas, project containers/networks/volumes removed |
| Screens | 23 consecutive `001_`-`023_` PNGs with signature/byte checks; eighteen have explicit DOM/hash receipts, five G captures retain their narrower original evidence |

## Receipts and Quality

- Installed: `reports/deployment/mybee-w80-ca00za9o-installed-platform-hr-isolation-r2.json`.
- Nine-DB: `reports/quality/w80-ca00za9o-installed-r2.db.json`.
- Read-only closure: `reports/quality/w80-ca00za9o-closure-r2.json`.
- Running Web/EOS IDs: `reports/quality/w80-ca00za9o-running-images-r2.json`.
- Reused clean images: N-r3 canonical release and packaged AE at `8d2702a2`;
  harness base `53fa7142` plus exact O file hashes; no image-context drift or build.
- Screens: `reports/mybee/w80-ca00za9o-nex-hr-history-b0d4468334e2/`.
- DEBUG: `reports/private/nex-hr-history-b0d4468334e2/`; protected files, no DGX.
- Focused 24 PASS, runner 93/93 statements and 12/12 branches (100%/100%):
  `w80-ca00za9o-focused-r2.xml`, `w80-ca00za9o-runner-coverage-r2.json`.
- Broader authority/entry/history/review regression: 256 PASS,
  `reports/quality/w80-ca00za9o-regression-r2.xml`.
- Ownership: 2,168 files exactly once, resolved missing/duplicate zero,
  `reports/quality/parallel/w80-ca00za9o-ownership-r1.json`.
- Ruff, formatting, Node syntax and diff checks PASS.

HR Gate reuse is bounded by identical owner/shared/quality code, all 43 selected
tests and critical-source hashes: original M-A Gate 901 PASS at statement
99.48437973915681% / branch 98.39034205231388%, unchanged 98%/96% floors.
New runner coverage is not merged into it. No new owner/Web/Repository Full Gate
is claimed for unchanged product code. The existing Starlette/httpx warning
remains non-blocking. This request does not authorize a new commit or push.

## Parent Decision

Close only row 13's Platform/Tenant administrative HR isolation. Payroll requires
the separate contract decision above; do not close it on a denied accounting
user or a project-capacity response. Post-HR-commit ACK loss, consistent installed
DR and AG observation remain OPEN. The inherited Tenant observability 502 in the
HR-limited topology is not diagnosed or accepted as healthy operations here.
Platform capability flags/menu visibility are not proof of an executed AG
control command. Parent A.9 remains NOT_GRANTED; Stage B remains BLOCK.
