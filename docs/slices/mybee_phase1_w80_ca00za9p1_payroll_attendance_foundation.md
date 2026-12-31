# W80-CA00Z-A.9P.1 Typed Payroll Attendance and Fresh Authority Foundation

- Date: `2026-12-31`.
- Status: `CLOSED_TYPED_AUTHORITY_AND_POSTGRES_COMPONENT`; not installed payroll acceptance.
- Contract: [A.9P frozen design](mybee_phase1_w80_ca00za9p_payroll_attendance_contract.md).
- Parent A.9: `NOT_GRANTED`; row 13 payroll acceptance `OPEN`; Stage B `BLOCK`.

## Implemented Boundary

This Slice prepares typed, unsigned attendance facts inside HR. It does not
issue the signed delivery, register a payroll HTTP success route, calculate pay
or certify an installed payroll consumer. A.9P.2 owns signing/strict consumption;
A.9P.3 owns installed acceptance.

| Component | Change |
|---|---|
| [Shared contract](../../services/_shared/nex_runtime/hr_payroll_attendance_contracts.py) | Frozen, extra-forbidden query/facts/summary; UUID company, bounded identities, ISO dates covering exactly one calendar month, strict nonnegative integer facts, complete-state gate and verified semantic hash |
| [Current company query](../../services/_shared/nex_runtime/hr_authority_contracts.py) | `hr:payroll-attendance:read` is admitted only by COMPANY context. Existing `HR_COMPANY_ACTIONS`, roster/workforce queries, SELF and TEAM are not widened |
| [OA profile](../../services/nex-oa/nex_oa/human_authority_profiles.py) | Explicit `PAYROLL_ATTENDANCE_CONSUMER`, adding only the payroll read action over ordinary membership scopes. Existing user creation and bounded Role/Group commands can provision it; no automatic grants/backfill |
| [HR reader](../../services/nex-hr/nex_hr/payroll_attendance.py) | Fresh current EOS/OA actor/company authority before storage; strict source/hash checks, post-read expiry check, typed refusal vs unavailability; only an internal `PreparedPayrollAttendance` result |
| [Monthly store](../../services/nex-hr/nex_hr/monthly_attendance.py) | One latest-close/employee-snapshot SQL read with Tenant/company/period/close binding; memory equivalent; no old CLOSED fallback after REOPENED |
| [Existing HR factory](../../services/nex-hr/nex_hr/app.py) | Wires the internal reader only when owner/persistence dependencies exist. No public/internal payroll HTTP route or compatibility fallback |

Existing `hr_attendance_period_close` and
`hr_monthly_attendance_capacity_snapshot` remain the only sources. No migration,
new table, queue, process, salary engine or owner service. No AE/EOS application
code change is needed: their existing administration facade and current-company
resolver already consume the admitted profile/action generically.

## Immutable Hash Compatibility

The original v1 snapshot hash includes the *preview* semantic hash as an input,
not its own final hash. Reconstruct that preview from the persisted facts before
verifying the snapshot. Extract the close/snapshot semantic projections in the
existing monthly module and use them for both creation and validation. All
digests still use `nex_runtime.semantic_hashes`; no local hash algorithm.

Independent legacy-expression regression verifies unchanged close and snapshot
hashes. Existing rows/locks are not rewritten. Random snapshot ID is excluded
from the old snapshot digest as before, while the new summary explicitly binds
that persisted ID along with close/snapshot/day/policy hashes. Fresh actor/OA
delivery metadata does not change the deterministic business summary.

`unpaid_classified_minutes` maps from the existing monthly unpaid total. It is
not an unauthorized-absence finding or an automatic salary deduction. Paid and
recognized classes are not assumed disjoint. Project capacity, raw events,
private reasons, medical/evidence documents, contacts, salaries and monetary
results do not enter the summary.

## Validation

- Focused query/summary/source/hash/authority and OA profile/Role/Group cases:
  **88 PASS**, `reports/quality/w80-ca00za9p1-focused-r3.xml`.
- New typed contract and authenticated reader: **147/147 statements, 36/36
  branches (100%/100%)**, isolated report
  `reports/quality/w80-ca00za9p1-focused-r3.coverage.json`; not merged into or
  substituted for the complete HR owner Gate.
- Existing OA user/authorization, AE administration/review, EOS workforce, HR
  close/projection/authenticated composition and stored-history regression:
  **173 PASS**, `reports/quality/w80-ca00za9p1-regression-r1.xml`.
- Ownership inventory: **2,171 files**, resolved missing/duplicate **0/0**,
  `reports/quality/parallel/w80-ca00za9p1-ownership-r1.json`.
- Fresh HR Slice Gate: **982 PASS /1 explicit opt-in skip**, all five checks
  PASS; statement **99.55882352941177%** (3385/3400), branch **98.6328125%**
  (1010/1024), unchanged **98%/96%** floors. Evidence:
  `reports/quality/w80-ca00za9p1-nex-hr-r1.gate.json` and
  `reports/quality/w80-ca00za9p1-nex-hr-r1.coverage.json`. The unrelated legacy
  I.6B entitlement-point PostgreSQL opt-in was not enabled; this does not waive
  that boundary or count it as payroll proof. The new P.1 PostgreSQL case ran.
- Gate contract validation: 313 schemas /325 examples /262 negative examples
  /11 OpenAPI; transition and demo-product dependency audits PASS, zero findings.
- Fresh owner-Gate nine-DB public/schema digest and cleanup checks also PASS:
  `reports/quality/w80-ca00za9p1-nex-hr-r1.db.json`.
- Ruff, formatting for new files, diff whitespace and **192 local file
  references** pass. No whole-file legacy reformat. Existing Starlette/httpx,
  SQLAlchemy/component and JUnit-property warnings are retained.

Unit tests deliberately author/corrupt isolated component inputs to exercise
validation. Those stubs are not claimed as installed identity, approved history
or signed payroll evidence.

## Actual PostgreSQL Component Proof

Reuse H.2/H.3 public source-review orchestration and isolated schema lifecycle
for actual OA/WC/EOS, adding the existing HR schema helper. Synthetic history is
input only: a real WC/EOS independent approval makes it an admitted source.
Through public AE facades, release calendar/schedule, assign the employee, map
the source, ingest two events, reconcile the workday, explicitly preview/close
the month and grant/revoke payroll access through OA Role/Group commands.

Reuse the original component identity/HR bootstrap. The only additional initial
administrator is explicitly the component bootstrap exception; payroll access
is never injected into membership, a receipt or SQL. No new payroll scope is
added to HR administrator or finance approver profiles.

R4 PASS verifies one real 480-minute employee snapshot, same business summary on
repeat/reconnect, company/Tenant/HR-without-payroll denials, missing employee and
expected-hash conflict, latest REOPENED refusal, revision-3 reclose/new summary,
explicit group revocation and preserved original close hash. Final database
counts are three close-history rows and two immutable employee snapshots.
All business changes use existing public AE handlers; evidence SQL is SELECT
only, apart from isolated-schema creation/migrations/cleanup.

This is **four-owner PostgreSQL/in-process HTTP TEST_MOCK component evidence**,
not Compose, TLS trust, an HR payload signature or installed payroll acceptance.
Actual human membership and owner resolution are used rather than authored
payroll authority receipts. Connection-pool recreation/reconnect is not a claim
of container/process restart. Test roles are not certified as production least
privilege.

- Receipt: `reports/quality/w80-ca00za9p1-postgres-r4.xml`.
- Nine-DB public row/schema digests unchanged and no isolated-schema residue:
  `reports/quality/w80-ca00za9p1-postgres-r4.db.json`.
- R1-R3 FAIL receipts and cleanup remain: the new harness first used the wrong
  EOS-to-HR service caller, then the internal spelling for a public AE period
  route, then incorrectly sent an operation ID to a READ-only preview selector.
  Correct only the harness to the existing contracts; no product permission,
  route or assertion was weakened to make those attempts pass.

## Continuation Decision

Source/report binding index:
`reports/quality/w80-ca00za9p1-closure-r1.json`. It records actual worktree file
hashes over base HEAD `53fa7142`, not a clean commit or a rebuilt image. Original
O/P uncommitted work and earlier receipt identities are preserved.

No unsigned payroll response is publicly available: the reserved owner route is
absent, not an implemented authorization-denial proof. Existing authenticated
monthly APIs remain unchanged. OpenAPI/admission locks are not modified by
these internal models or the new opt-in human profile.

Next is only **A.9P.2: HR-Purpose Key Admission and Strict Signed Owner/AE
Consumer**. It must implement signing, purpose-separated trust, strict response
verification, currentness and redaction before registering a successful payroll
read. Do not label this preparation as Stage-A payroll acceptance. Parent A.9
remains NOT_GRANTED; Stage B remains BLOCK. No DGX, image rebuild, Repository
Full Gate, commit or push is claimed in this Slice.
