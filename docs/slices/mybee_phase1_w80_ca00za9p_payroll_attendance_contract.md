# W80-CA00Z-A.9P Payroll Attendance Summary Contract and Authority Reconciliation

- Date: `2026-12-31`.
- Status: `CLOSED_SOURCE_BACKED_DESIGN_ONLY`.
- Parent: [A.9 acceptance reconciliation](mybee_phase1_w80_ca00za9_acceptance_evidence_reconciliation.md), row 13 payroll subset remains `OPEN`.
- Entry: [A.9O payroll contract gap](mybee_phase1_w80_ca00za9o_installed_platform_hr_isolation.md#separate-payroll-contract-gap).
- Parent A.9: `NOT_GRANTED`; Stage B: `BLOCK`; Stage C is not activated.

## 1. Scope and Decision

Stage A section 13.1 requires a payroll consumer to receive a signed monthly
pay-impact summary and approved snapshot reference, not unrestricted attendance
events. Freeze that missing contract before implementing its positive acceptance.
The result is attendance facts relevant to a later payroll calculation, not a
salary amount, automatic deduction, PayrollRun, payslip, tax calculation, payment,
GL Posting or Project labor allocation.

Reuse immutable HR close/snapshot storage, current OA authorization, EOS company
context, signed service transport and the public AE facade. No new owner service,
process, worker, queue, business table or migration is justified by this read.
All new operation/profile/schema/route names below are reserved design names;
none is admitted or activated by this documentation Slice.

## 2. Source-Backed Inventory

| Existing source | Proven behavior and reuse | Missing boundary |
|---|---|---|
| [Stage A section 13](../transition/MyBee_Phase1/NeX_MyBee_W80_CA00Z_A_Work_Schedule_Access_Event_Leave_Exception_and_Attendance_Period_Close_Foundation_v1.0.md#13-privacy-and-projection) | Separates payroll, PM, HR and administrative projections | Payroll-specific signed summary and authorized consumption |
| [OA human profiles](../../services/nex-oa/nex_oa/human_authority_profiles.py) | Separate attendance employee/manager/operator/administrator and HR-document profiles; bounded delegable scope list | No payroll consumer profile or scope; accounting approver is not payroll authority |
| [Shared HR authority models](../../services/_shared/nex_runtime/hr_authority_contracts.py) | Frozen, extra-forbidden queries and current authorization; explicit company-action admission | Payroll action is not currently admitted |
| [EOS workforce authority](../../services/nex-eos/nex_eos/hr_workforce_authority.py) | `resolve_context()` checks current OA, active actor and current company; 60-second authority | Admit the narrow payroll action, not broad historical roster access |
| [HR stored-close review](../../services/nex-hr/nex_hr/attendance_review.py) | H.4E `close_history` uses fresh current context without recomputing historical roster authority | Reuse this separation for a finalized payroll summary |
| [Monthly engine/store](../../services/nex-hr/nex_hr/monthly_attendance.py) | Close/reopen revisions, immutable employee snapshots; SQL `get_capacity()` excludes any superseded close, including REOPENED | Typed payroll whitelist, source identifiers, signing and consumer validation |
| [Migration 2707](../../database/nex-hr/migrations/2707_hr_attendance_period_close.sql) | `hr_attendance_period_close`, `hr_monthly_attendance_capacity_snapshot`, unique revisions and UPDATE/DELETE rejection triggers | Existing columns suffice for this read; no duplicate payroll ledger |
| [Monthly internal API](../../services/nex-hr/nex_hr/monthly_attendance_api.py) | Caller/audience/scope checks and authenticated owner dependencies; capacity returns totals/hashes | Inbound OA-signed service JWT does not sign the response payload |
| [AE attendance facade](../../services/nex-ae-api/nex_ae_api/attendance_facade.py) | Public session-backed HR entry and strict owner consumer | Payroll-specific public read, response verifier and safe projection |
| [OA signer](../../services/nex-oa/nex_oa/token_signing.py), [OpenBao Transit adapter](../../services/nex-oa/nex_oa/openbao_transit_signer.py) | Established external key-custody and RS256 integration pattern | No HR-purpose payload signer/key admission; do not reuse OA issuer or NSL artifact keys |

`MonthlyAttendanceService.get_capacity()` returns `project_claimable_minutes`
and other totals but not explicit `close_id`/`snapshot_id`. Its `semantic_hash`
is a digest, not a digital signature. The private store already has those IDs;
the new reader must use that store instead of disguising the current capacity
response as a payroll response.

## 3. Reserved Operation, Identity and Authority

| Contract | Frozen design |
|---|---|
| Canonical operation | `HR.PAYROLL_ATTENDANCE.GET`, protected READ; no WC decision or NSL activation required for this API entry |
| OA action | `hr:payroll-attendance:read` |
| Human profile | `PAYROLL_ATTENDANCE_CONSUMER`; dedicated read privilege, no HR review/close/reopen/entitlement permission |
| Public entry | `GET /api/v1/hr/attendance/payroll-summary` in existing AE API |
| Owner entry | `POST /internal/v1/payroll-attendance:resolve` in existing HR API |
| Initial service caller | Existing `nex-ae-api`, service token audience `nex-hr`, `service:call` plus the exact action; no implicit EOS/other-service caller |

OA must define and admit the profile through its existing versioned profile and
Role/Group provisioning path. An authorized Tenant administrator may explicitly
assign the admitted profile within its Tenant through the public administration
facade; possessing administrative authority does not grant the profile to self
or anyone else implicitly. Extend the existing bounded delegation policy with
this exact approved profile/action only. Do not accept arbitrary caller scopes,
edit a database grant, request browser login scopes or copy HR administrator
authority to make a test pass. Preserve session invalidation on grant changes.

At every read AE resolves the current session subject/Tenant, then HR asks EOS
for fresh `COMPANY` context with the exact new action. EOS checks current OA and
active actor/company as it does now. A selector is never authority. Historical
membership, an old close, a signed summary, a former manager role, finance
approval rights or a Platform title cannot replace this check. Future service-only
payroll consumers require separate admission; do not synthesize an employee from
a service identity or widen the existing resolver now.

## 4. Input and Storage Selection

The public query contains only `company_id`, `employee_ref`, `period_start`,
`period_end` and optional `expected_snapshot_hash`. The owner request uses the
same typed selectors; Tenant/actor come only from trusted, authenticated AE
context. Reject supplied authority/roster receipts, action, scope, source rows,
signature, summary values and unknown fields. IDs are bounded nonempty values,
company is a UUID, dates are a single complete calendar month, and an expected
hash must have the existing `sha256:` shape.

1. Authorize the active current actor before checking target existence; require
   selector company to equal EOS current company context.
2. Read the latest period close and exactly its employee snapshot, bound by
   Tenant/company/period/close ID/revision. Reuse the existing latest-close SQL
   predicate in one consistent read; never choose an older CLOSED row after
   REOPENED. Do not join historical rows by employee alone.
3. Require latest state CLOSED, close `unresolved_count == 0`, snapshot
   `completeness_state == COMPLETE`, `unresolved_minutes == 0`, valid source
   hashes and matching IDs/revision. Verify the stored semantic bindings using
   the existing domains/helper. No inference from zero unresolved minutes alone.
4. A missing snapshot is not zero attendance. Deny an expected-hash mismatch.
   A former employee's approved historical snapshot is not rejected merely
   because the target is now inactive; it remains bounded by that snapshot's
   company and the caller's current company authority. The caller must be active.
5. Do not require historical roster re-admission merely to read the stored close.
   A retired historical source is not a current grant and is not permission to
   recompute attendance. Corrections use existing reopen/reclose; finalized
   history is not rewritten or silently substituted.

No new snapshot or business revision is inserted on READ. If the existing store
needs a joined read to return close metadata with its snapshot, add only that
repository method, reusing its transaction conventions. Do not duplicate the
monthly engine or import HR's database into AE/EOS.

## 5. Minimal Summary and Semantic Identity

Reserve schema `hr.payroll-attendance-summary.v1` with these allowlisted fields:

| Field group | Contents |
|---|---|
| Identity | Schema version, Tenant, company, employee reference, period start/end |
| Approved source | `close_id`, `close_revision`, `close_hash`, `snapshot_id`, `snapshot_hash`, `day_revision_set_hash`, close `policy_hash` |
| Minute facts | `scheduled_regular_minutes`, `recognized_regular_work_minutes`, `paid_non_project_minutes`, `paid_leave_minutes`, `unpaid_classified_minutes`, `approved_overtime_minutes` |
| Completeness | `completeness_state: COMPLETE`, `unresolved_minutes: 0` |
| Semantic binding | `summary_hash` over the complete allowlisted body, excluding itself |

Minute values are strict nonnegative integers, never booleans/floats. Map
`unpaid_classified_minutes` directly from existing `unpaid_absence_minutes`:
the engine sums daily `unpaid_minutes`, which can include approved unpaid leave.
It is not proof of unauthorized absence, disciplinary action or a legal salary
deduction. The paid/recognized categories are not guaranteed disjoint; do not
sum them into payable minutes or apply a rate. Overtime remains separate.

Exclude Project-claimable capacity, raw access times/device/location, daily rows,
private leave/rejection reasons, attachments/medical documents, contact data,
other employees, salaries, bank details, rates and computed money. Use stored
period dates; do not relabel an old close using today's company timezone/policy.

Use `nex_runtime.semantic_hashes.semantic_sha256_hash_ref` with domain
`nex.hr.payroll-attendance-summary.v1` and the existing canonical JSON conversion.
Do not add a local hash helper. Source IDs/hashes are stable for the same
snapshot; actor, current OA revision, observation time, expiry, signing key and
signature are delivery metadata and are excluded from this business hash.
Exact replay/restart of the same snapshot yields the same summary hash; a
reclose changes its source identity. Do not promise identical transport bytes.

## 6. Signed Delivery and Currentness

Reserve `hr.payroll-attendance-delivery.v1`: the typed summary plus
`attestation_jws`. The attestation is an HR-issued compact JWS, using established
RS256 signing/verification libraries and the existing external-custody pattern,
not handwritten cryptography. Its explicit protected `typ` is
`nex-hr-payroll-attendance+jwt`; allowlisted `alg`/`kid` must match independently
admitted HR-purpose key metadata. No token-provided URL/key is trusted.

Bind claims to `iss: nex-hr`, `aud: nex-ae-api`, current actor `sub`, Tenant,
company, employee, period, summary/source hashes, current OA revision and company
authority hash, observation/issue/expiry times. Expiry is no later than the EOS
authority expiry or 60 seconds after issuance, whichever is earlier. AE verifies
signature, exact purpose/issuer/audience/identity, times and recomputed typed-body
hash before projecting a result. A successful HTTP status is not sufficient.

Reuse the installed OpenBao service for a separately provisioned HR-purpose key,
restricted HR signing policy and admitted public verification metadata/rotation.
Do not share OA token-issuer private keys, NSL artifact keys, root tokens or local
test PEMs with installed HR. A small common custody adapter may be extracted
only after an implementation audit; HR must not import the OA application as a
dependency. Provisioning, runtime resolution and verification remain separate.
Missing key metadata, unavailable custody, unknown key, malformed signature or
invalid owner data fail closed; no unsigned/hash-only compatibility fallback.

Signing may outlive a concurrent reopen or authority change. Recheck current
authority expiry/revision and latest source after signing; return a conflict or
denial rather than releasing an already superseded result. A delivery describes
the checked observation, not an irrevocable distributed lock. A later consumer
must reauthorize online and resolve with `expected_snapshot_hash` before using
it as current. An old signature remains evidence of a past observation, not a
bearer credential, payroll execution permission or a guarantee after reopen.
Do not claim this Slice implements a future payroll commit transaction.

## 7. Failure, Privacy and Compatibility Contract

| Condition | Required outcome |
|---|---|
| Invalid/extra input, invalid month/hash | Typed 422 before storage |
| Missing/inactive/revoked current actor, missing exact scope, foreign company/Tenant | Typed 401/403 as appropriate; do not reveal target existence |
| Authorized target has no approved monthly snapshot | Typed 404, never a fabricated zero summary |
| REOPENED, superseded/mismatched expected source, incomplete/corrupt bindings | Typed 409; no old-close fallback |
| OA/EOS/store/signer unavailable or invalid upstream delivery | Typed 503; no cached-success/unsigned response |

Use existing problem envelopes and `Cache-Control: no-store`. Final error-code
spellings belong to the typed contract implementation, not independent literals
in each layer. Do not log summary/JWS/raw HR facts in ordinary logs, AG or DEBUG
payload capture; retain only operation/outcome, opaque evidence reference and
redacted timing. Private acceptance evidence remains access-restricted. A payroll
view is read-only and does not expose HR review/close controls or raw JSON.

Existing SELF/team/manager/group/HR/capacity/entitlement paths remain compatible.
Do not widen `HR.ATTENDANCE_CAPACITY.GET`, modify old immutable locks, reinterpret
old receipts or change their original source identity. Any changed OpenAPI,
scope/trust manifest or immutable active alias requires the normal reviewed
snapshot/admission update; this design document changes none of them.

## 8. Ordered Follow-Up and Required Acceptance

These are follow-up boundaries, not completed implementation in A.9P:

1. `A.9P.1` Typed summary/query and fresh OA/EOS authority: admit the dedicated
   profile/action and public provisioning path, reuse latest-close repository,
   whitelist/hash semantics and strict negative/replay tests. No signer bypass
   may make an unfinished response publicly successful.
2. `A.9P.2` HR-purpose key admission and strict signed owner/AE consumer: external
   custody, purpose-separated key/rotation, signed service scopes, bounded
   delivery, currentness and failure/redaction branches; normal contract locks.
3. `A.9P.3` Installed payroll projection acceptance: public profile assignment,
   actual nonempty approved month, authorized payroll read and separate ordinary,
   manager, HR-without-payroll, Tenant/Platform negative controls; user suspension
   and scope revocation, cross-Tenant/company/employee substitution, incomplete
   close, stale/invalid signature, reopen/reclose and signing-time drift; real
   restart/replay, numbered Playwright evidence and nine-DB/runtime zero residue.

Use input fixtures only, public AE provisioning/read/approval paths, existing
independent close authority and SELECT-only database evidence. Mocked keys and
owner responses prove unit behavior only, not installed trust or payroll
acceptance. No fixed Tenant/company/employee/amount, direct grant/snapshot
injection, broad administrator permission or new queue/table. DGX is unnecessary.
HR floors remain 98% statement /96% branch with no omissions or threshold changes.
Run relevant owner/contract regressions and actual isolated PostgreSQL checks for
implementation; run Full Gate at its normal admission boundary. Do not rerun the
completed O journey merely to produce a new receipt for this design.

## 9. Validation and Parent Decision

Implementation progress is tracked separately in
[A.9P.1 typed payroll and fresh authority](mybee_phase1_w80_ca00za9p1_payroll_attendance_foundation.md).
The original design-only evidence below retains its own scope; implementation
does not retrospectively turn it into installed payroll acceptance.
The subsequent [A.9P.2 signed owner/AE consumer](mybee_phase1_w80_ca00za9p2_signed_payroll_read.md)
tracks purpose-separated trust, delivery and currentness implementation; actual
installed payroll acceptance remains a separate A.9P.3 decision.
That implementation is tracked in
[A.9P.3 installed payroll projection](mybee_phase1_w80_ca00za9p3_installed_payroll_acceptance.md),
without changing the original design-only evidence below.

Source inspection confirms the gap and the existing no-old-CLOSED-after-reopen
selection; the current month-close/current-authority/privacy regression is
recorded separately below. This document does not assert payroll tests exist or
that a cryptographically signed payroll response has been issued.

- Source baseline: product sources inspected at `53fa7142`; existing uncommitted
  O acceptance harness/documents are preserved, not treated as deployed changes.
- Existing monthly close/projection, EOS workforce authority, authenticated HR
  composition, AE review and H.4E stored-history regression: **107 PASS**, zero
  failures/errors/skips, 9.58 seconds. Receipt:
  `reports/quality/w80-ca00za9p-existing-boundary-r1.xml`. These are existing
  unit/component boundaries, not a new payroll or actual PostgreSQL acceptance.
- Local Markdown file-reference check: **182 checked, zero missing** across
  this document, parent reconciliation and README. Diff whitespace check PASS.
- One existing Starlette/httpx deprecation warning; no dependency change here.
- No product/API/profile/schema/lock/migration or deployment change in A.9P.
- No new image build, Docker/DB/live journey or Repository Full Gate is claimed.
- Existing HR coverage evidence is not recalculated or renamed as a fresh Gate.
- No commit or push is authorized by this continuation request.

Close the source-backed contract-design gap only. Row 13's positive payroll
acceptance remains OPEN until A.9P.1-P.3 pass. Post-HR-commit ACK loss and
consistent installed DR/AG observation retain their separate boundaries.
Parent A.9 remains NOT_GRANTED and Stage B remains BLOCK.
