# W80-CA00Z-A.9I Governed Leave Cancellation And Balance Restoration Contract

- Date: `2026-12-29`.
- Status: `I1_I2A_I2_I3_I4_I5_I6A_I6B_CLOSED_I6_INSTALLED_PASS_FULL_GATE_RECONCILIATION_PENDING`.
- Parent: `W80-CA00Z-A.9`, original acceptance item 9.
- Initial design source reviewed: `618f584b89aa42f388746f6c12fb0d4573fd7a0b`; executable
  sources remain identical to `b7ff5c45`. Existing uncommitted acceptance
  test/document supplements are retained, not reverted.
- Parent installed acceptance: `NOT_GRANTED`; Stage-B entry: `BLOCK`.
- This is an additive controlled amendment. I.1 adds contracts and isolated-schema
  migration proof; it does not rewrite old receipts, admitted v2 contracts,
  public database rows, permissions or immutable lock bytes.

## 1. Scope And Initial Source Findings

Close the distinction between a ledger that can calculate RELEASE and a product
that can authorize cancellation of an approved leave. Reuse OA, WC, EOS, HR and
AE/Web; add no owner service, process, queue or table by default. This is not a
payroll refund, statutory leave policy, termination settlement or carry-forward
implementation. Company policy remains versioned and explicitly admitted.

| Current source | Finding and required consequence |
|---|---|
| [Shared v2 contracts](../../../services/_shared/nex_runtime/hr_effect_contracts.py) | Four approved operations, no cancellation. Existing v2 identity/hash/validation must remain unchanged. |
| [EOS observer/source](../../../services/nex-eos/nex_eos/hr_approval_effects.py) | Terminal independent approval creates an immutable source and existing outbox child. Reuse this ownership and transport, not a browser-authored receipt. |
| [HR verified consumer](../../../services/nex-hr/nex_hr/verified_approval_effects.py) | Approval immediately persists both RESERVE and the future-dated USE. RELEASE alone cannot neutralize that future USE. |
| [Leave ledger](../../../services/nex-hr/nex_hr/leave_ledger.py) | Scope lock, proven entitlement period, conservation and immutable events exist. Current proven-source whitelist excludes a future cancellation schema. |
| [Day evidence](../../../services/nex-hr/nex_hr/attendance_effect_evidence.py) | Reads v2 USE only. Correcting the balance without netting day evidence would still count cancelled leave in attendance/capacity. |
| [Existing HR migrations](../../../database/nex-hr/migrations/2709_hr_leave_entitlement_authority.sql) | Operation/source CHECKs and the original event-kind CHECK need an additive migration; a no-migration claim is not valid. |
| [Month serialization](../../../services/nex-hr/nex_hr/attendance_transactions.py) | Existing company/month transaction lock must also protect cancellation versus close/reconcile. |
| [EOS outbox](../../../services/nex-eos/nex_eos/outbox_publication.py) | Backoff is bounded; non-retryable errors or five attempts become BLOCKED. Reopen must not rely on an imaginary unlimited automatic retry. |

Read the [parent reconciliation](../../slices/mybee_phase1_w80_ca00za9_acceptance_evidence_reconciliation.md)
for the eighteen-row matrix and reused I12/F5 receipts. This amendment does not
reclassify component transport as installed evidence or reopen completed H.4.

## 2. Product And Approval Contract

The canonical cancellation operation is `HR.LEAVE.CANCEL`. It is an owner-service
contract/handler, not a new process and not an implicit NSL activation.

1. An approved leave remains an APPROVED immutable original document/revision,
   case, effect and ledger history. Do not call `cancel_draft`, change the
   original approval decision, or DELETE/UPDATE its RESERVE/USE rows.
2. Create a separate non-monetary cancellation DRAFT through the existing
   electronic-approval document path. It references one original approved
   document/revision and a non-empty set of original day effects. No Project
   Code, amount, journal or artificial budget is required.
3. The employee selects dates/minutes, supplies a mandatory reason, reviews the
   preview and explicitly submits. The initial requester is the original active
   employee, not an arbitrary employee ID. HR-on-behalf, inactive-employee and
   legacy-source cancellation require a later explicit authority amendment;
   they are denied, not inferred from an administrator title.
4. Reuse the current organization/policy resolver, generic APPROVAL/CONSENT/
   REFERENCE lines, WC human claims/decisions and EOS terminal finalizer. Require
   an independent organizational approval and blocking current `hr_approver`
   consent. The requester cannot approve or consent to their own cancellation;
   manual selection cannot remove mandatory stages or reduce SoD.
5. Rejection creates no cancellation effect or balance change. It remains a
   terminal immutable case; correction uses the existing new-revision/re-entry
   contract, never overwriting the rejected decision.
6. Partial cancellation is allowed only in integral positive minutes against
   selected original day effects. Sum of all committed cancellations of each
   original effect must not exceed its original approved quantity. A user may
   not choose a different leave class, entitlement period or destination year.
7. Initially one cancellation document targets one employee/company/leave class
   and one proven entitlement period. Multi-day targets in that period are
   applied all-or-nothing. Cross-period selections require separately reviewed
   requests; do not silently split authority or roll expired credit forward.

The preview binds original document/revision/content hash, selected effect IDs,
requested minutes, already committed cancellation quantities, current policy/
line version, company timezone and current OA authority. Recheck at submit and
terminal approval. Preview is not a grant. Target IDs and expected hashes are
selectors/CAS assertions; EOS derives the authoritative facts.

## 3. Policy And Effective-Time Boundary

| Condition | Initial rule |
|---|---|
| Future leave, not yet used | Independent approval/HR consent may release selected minutes; future persisted USE must also be offset. |
| Leave date elapsed, month open | Treat as a correction that approved leave was not taken, not an automatic refund of leave actually taken. Require explicit current HR consent, correction reason and policy permitting retroactive correction. Default policy denies retroactive correction until explicitly configured. |
| One or more affected months CLOSED | Draft/review may explain the blocker, but restoration cannot commit. A separately authorized operator must explicitly reopen each affected month, then reconcile and reclose. Never auto-reopen. |
| Entitlement period expired | Restore/correct only the original period after the relevant close controls. No new credit in the current period and no automatic carry-forward or payroll adjustment. |
| Partial real use | Only the independently approved not-taken portion may be cancelled; raw access punches alone do not prove cancellation entitlement. |
| No proven original v2 source/HR receipt | No legacy/hash-only upgrade. A valid source awaiting original HR delivery is a dependency-pending condition; an invalid source is a hard denial. |

The current source is date/minute-based, not a time-of-day leave interval.
Same-day cancellation therefore uses the correction policy, not an assumption
that some hours have not yet been used. Partial minutes never prove actual use.

Policy version, effective dates and the retroactive setting are immutable
submission/approval inputs. Use an admitted cancellation definition/policy version
and existing storage, not a new mutable flag consulted after approval. If the
storage-fit audit cannot represent these policy bindings unambiguously, stop
before implementation and document the smallest required contract delta.

## 4. Owner-Derived Cancellation Authority

Add a separate versioned authority, `eos.hr-leave-cancellation.v1`, with handler
`nex_hr.leave_cancellation.v1`. Do not widen/rewrite existing v2 receipt bytes or
reuse `hr.leave-entitlement-authority.v1` as a cancellation decision.

The authority binds at least:

- Tenant, company, employee, leave class, original entitlement period;
- original document/revision/content hash and each original effect ID/hash;
- original RESERVE/USE identities and approved quantity for each target;
- cancellation document/revision/content hash, mandatory reason hash, policy
  version/hash, selected line hash and ordered independent decision evidence;
- per-target requested minutes and deterministic ledger effective dates;
- stable cancellation effect identity and semantic hash.

Use existing `nex_runtime.semantic_hashes` and versioned domain separation, not
a local duplicate hash function. Canonically order and deduplicate targets;
Browser order must not change semantics. One cancellation revision creates one
batch authority/business operation/outbox event. HR commits the batch receipt
and all target ledger pairs atomically in the existing tables.

Preserve the common reference-only event, signed EOS-to-HR route, restricted
HR-to-EOS source read and bound ACK shape wherever wire-compatible. Dispatch
authority by its explicit schema, retaining strict v2 validation and unknown-
schema denial. Do not replace the v2 handler's default branch with an unsafe
catch-all for new effect kinds.

EOS serializes terminal cancellation allocation against the original business
operation rows, in stable target order. Re-read already COMMITTED cancellation
authorities under that lock before issuing another. This prevents two distinct
requests from both approving more than the remaining quantity. HR independently
enforces the same cumulative bound under its existing leave scope lock; neither
service trusts Browser remaining balances or the other's unverified counters.
Bound JSONB/repository queries; do not scan unlimited Tenant history. Any needed
supporting EOS index is justified by the storage/query audit, not assumed absent.

## 5. Append-Only Compensation And Conservation

Introduce a positive-quantity `USE_REVERSAL` event, explicitly bound through
`prior_event_ref` to the original USE. Pair it with a positive RELEASE bound to
the original RESERVE. No generic CREDIT or entitlement ADJUST substitutes for
cancellation; no negative USE or deletion rewrites the original event.

For each target of cancelled quantity `x`:

```text
release_date = max(original.reserve_from,
                   min(cancellation_decision_company_date, original.leave_date))
USE_REVERSAL(x): effective_date = original.leave_date; prior = original USE
RELEASE(x):      effective_date = release_date;        prior = original RESERVE
```

The dates are frozen by EOS authority, not recomputed using the worker's
delivery/retry clock. Both entries have deterministic target-specific identities
and commit with the cancellation receipt in one HR transaction.

At every effective-date boundary, with rows restricted to the same proven scope
and original entitlement period:

```text
net_used = sum(USE) - sum(USE_REVERSAL)
reserved = sum(RESERVE) - sum(USE) - sum(RELEASE) + sum(USE_REVERSAL)
available = sum(CREDIT) + sum(ADJUST) - net_used
usable = available - reserved
```

In addition to nonnegative available/reserved/usable, enforce per-original
`0 <= cancelled <= original_quantity`, `net_used >= 0`, and equal RELEASE/
USE_REVERSAL quantities for each cancellation target. A wrong original, period,
class, prior reference, unmatched pair or conflicting replay rolls back all rows.

Example: opening 960, approved 480, cancelled 240 before the leave date. After
the cancellation decision: available 960, reserved 240, usable 720. On the leave
date: net used 240, available/usable 720, reserved zero. Adding RELEASE alone
would instead make reserved negative when the original future USE takes effect.

The day-evidence collector must validate original and cancellation authorities
and derive net leave per original USE, not sum all historical USE rows unchanged.
Its evidence hash includes cancellation lineage even when net minutes become
zero. Corrections append new day revisions; a missing access day after full
cancellation remains unresolved, not invented as worked time. Old closed
snapshots stay byte-identical; reclose yields a new revision only after valid
reconciliation and fresh current workforce/OA authorization.

## 6. Transactions, Delivery And Recovery

1. HR acquires affected company/month locks in stable chronological order, then
   the employee/class/period ledger lock. Reuse/extract existing lock primitives;
   do not nest independent owner transactions or reverse the order in other
   participating writers. Recheck closed state and cumulative quantities under
   those locks. Test cancellation versus close, original delivery and ADJUST.
2. Only HR commit produces the final ACK. A failure after any INSERT rolls back
   the entire batch. Duplicate delivery returns the identical persisted ACK;
   changed semantics never reuse that identity.
3. A previously committed effect may replay after a later close or requester
   revocation, subject to signed service admission and exact immutable lineage.
   This is recovery of an existing decision, not permission for a new user
   request. All new public requests/read access retain fresh OA checks.
4. Original-source delivery lag and transient transport failures use existing
   bounded retries. Missing permission, tamper, over-cancellation and foreign
   scope fail closed. A CLOSED-period race makes zero HR mutations and remains
   visibly unapplied; do not ACK it as restored or undo EOS approval by SQL.
5. Reuse the existing outbox's PENDING/BLOCKED/PUBLISHED lifecycle. After explicit
   reopen/dependency recovery, an authorized audited redrive must CAS the same
   blocked event back to PENDING, preserving event ID/payload hash, failure
   provenance and attempt count. Reuse a suitable public recovery command if
   source audit finds one; otherwise implement a narrowly scoped AE/EOS redrive
   command. No direct DB repair, new queue or infinite retry is acceptable.
6. Expose approval outcome separately from effect outcome: pending approval,
   rejected, approved/awaiting effect, blocked/reopen required, and applied.
   Derive these from existing case/outbox/HR receipt, not a second mutable
   business-state table. Exact redrive/restart must not restore credit twice.

## 7. Storage, Compatibility And Installed Product Entry

| Boundary | Reuse and planned change |
|---|---|
| EOS document/revision/case/decision | Existing storage; new typed catalog definition/template and authority JSON. Original APPROVED source remains readable after cancellation. |
| EOS business operation/outbox | Existing atomic coordinator and publisher; one batch event, original-target locking and recovery binding. |
| HR receipt | Existing immutable table; admit only the new cancellation schema with matching CANCEL operation and mandatory proven period/source binding. |
| HR leave events | Existing immutable table and `prior_event_ref`; add USE_REVERSAL CHECK admission and validated compensation pairs. |
| HR day/month/capacity | Existing revision stores and close/reopen; extend validated evidence reduction, never edit snapshots. |
| AE/Web | Existing owner-scoped document draft/review/submit/approval pages plus original-leave selection, cancellation preview/status and bounded recovery UX. |

An additive HR migration is expected for operation, source-shape and event-kind
CHECKs. Allocate its version from the current migration inventory at coding
entry, not a hardcoded expected head. Preserve existing v2 and entitlement
constraints and all UPDATE/DELETE protection. No positive old-history backfill,
trigger disabling or receipt conversion is permitted. No new table is planned;
document a demonstrated storage gap before changing that decision.

Register the new operation/handler in every actual public/catalog boundary,
including EOS inventory lookup, catalog activation validation and AE response
admission. A model class alone is not activation. Preserve the frozen 46-document
baseline and its history; add a reviewed versioned catalog extension rather
than silently rewriting an old inventory/lock or changing a test count to pass.

Use explicit current OA `hr:leave:cancel` for self cancellation and a separately
bounded `hr:leave-cancellation:retry` for operational redrive. Existing approval/
consent actions and `hr_approver` role remain separately required. Profile
publication does not grant existing accounts new scopes by implication. Browser
cannot select actor, authority receipt, event kind, period or a new entitlement.
Use existing signed service grants unless the reviewed owner API requires a
precise delta; do not recreate retired WC-to-HR delivery.

The public preview operation is `HR.LEAVE_CANCELLATION.PREVIEW`; draft/submit/
decision reuse the electronic-document APIs. An added recovery command uses
`HR.LEAVE_CANCELLATION.RETRY_EFFECT`. All follow the existing three-part naming
rule and converge on owner handlers. NSL compiler/runtime/wheel and capability
activation are outside this amendment.

OpenAPI/transitive-schema changes require reviewed new immutable compatibility/
admission/release and paired activation/rollback artifacts before OCI promotion.
Keep old bytes and exact checks; do not substitute a new digest into a historical
receipt. Privacy-safe UI shows original leave, requested/remaining minutes,
reason to authorized reviewers, approval and effect status. AG ordinary logs
contain IDs/codes/timing, not leave reasons, credentials or raw authority JSON.

## 8. Sequential Implementation Slices

| Slice | Scope | Exit proof |
|---|---|---|
| A.9I.1 | Typed cancellation/preview/policy contracts, storage-fit, additive migration and catalog extension design | Exact schema/identity vectors, backward-v2 rejection/replay, actual PostgreSQL CHECK/immutable/replay migration proof; no runtime activation yet |
| A.9I.2 | EOS owner-derived draft/preview/submit, independent approval/HR consent, terminal source/outbox | Rejection zero mutation, SoD/fresh OA, immutable original, distinct-request cumulative over-cancellation race |
| A.9I.3 | HR atomic compensation, validated net day evidence and month serialization | Future/past-open/full/partial, all-or-nothing multi-date, expiry/original-period isolation, closed-month refusal and conservation |
| A.9I.4 | AE/Web selection/review/effect status, explicit recovery command, OA profiles and versioned contract admission | Public-facade input rejection, role separation, no false restored-success, same-event redrive and installed configuration compatibility |
| A.9I.5 | Actual OA/WC/EOS/HR PostgreSQL protected gate | Concurrent cancel/close/adjust/original delivery, rollback, ACK loss, restart/replay, cross-Tenant, revocation and zero residue; HR >=98% statement/>=96% branch |
| A.9I.6A | Corrective human HR requester/consent provisioning before I.6 | Opt-in OA profiles, explicit existing-account Role/Group composition, current OA/login/session/SoD, additive immutable admission, actual PostgreSQL and strict HR Gate; no installed PASS implied |
| A.9I.6 | Extend existing H.4/G installed acceptance; parent matrix reconciliation | Real signed/public approval-to-HR cancellation, numbered Playwright/DEBUG evidence, restart/redrive, current-source OCI and Repository Full Gate; no blanket parent closure |

Proceed one Slice at a time. At I.2 run affected schema/API/authorization
Checkpoint; at I.5 run the protected PostgreSQL and strict HR Gate before an
installed run. Final quality retains canonical two-lane execution, repository
96%/94% and HR 98%/96%, without exclusions, merged supplemental coverage or
weakened locks. No DGX provider is needed. Clean-source commits/image promotion
and any push remain separate from this documentation task.

## 9. Acceptance And Parent Handoff

The subsequent [I.3 HR owner record](../../slices/mybee_phase1_w80_ca00za9i3_hr_compensation_and_net_attendance.md)
closes atomic compensation, validated net day evidence and the strict HR Gate
(841 passed, 99.500936% statement/98.353909% branch). Existing month locks are
shared in chronological month-before-ledger order, including original v2 leave
delivery. Additive migration 2711 adds a nullable leave-evidence hash to the
existing immutable day table plus lookup indexes: a cancelled but unreconciled
day must not silently enter a new month close. Old rows/snapshots and wire-v2
contracts remain unchanged. This justified internal persistence extension adds
no table/queue/process and is not installed/public cancellation activation.
I.4-I.6 and the independent parent A.9 matrix remain required.

Required positive vectors include five admitted leave classes, full and partial
future cancellation, approved open-period correction, multi-date atomicity,
original-period restoration without carry-forward, and identical restart/ACK-
loss replay. Test all effective-date boundaries, not only today's balance.

Required negatives include draft/rejected/unproven original, wrong owner,
cross-Tenant/company, inactive actor, stale policy/preview/approval line, self-
approval, missing HR consent, duplicate target, over-cancellation, foreign prior
event, unsigned/unknown schema, altered hash, close race, wrong latest reopen,
and delivery conflict. Expired historical grants must not confer current scope.

Use actual PostgreSQL for concurrent invariants; SQLite alone is insufficient.
Installed business mutation uses Web/public AE APIs only; fixtures are input
data, never authority. DB access is SELECT evidence except isolated operational
migration/backup/restore/cleanup. Real signed service calls, owner decisions,
existing workers, `001_`-prefixed authenticated screenshots and private DEBUG
receipts are required. Network mocks are component tests only.

I.6 may close the cancellation part of parent acceptance item 9 only after those
proofs pass. Other missing A.9 installed role/reclose, backup/restore and AG
observations remain independently required. This design does not grant A.9,
Stage B, production least privilege, new runtime functionality, or installed PASS.

## 10. Initial Documentation Verification

- Source review confirms the v2 operation list, pre-persisted future USE,
  five-kind original ledger CHECK, restricted proven-source whitelists,
  v2-only day evidence and existing five-attempt outbox BLOCKED behavior.
- Seven positive arithmetic vectors and two negative design controls verify
  full/partial future cancellation, open-period correction, cumulative partial
  restoration, the RELEASE-only negative-reservation defect and the quantity
  bound. These are equation checks, not execution of an implemented handler.
- All 151 local links in the new contract and three linked parent/README
  documents resolve; `git diff --check` passes. Existing uncommitted test and
  acceptance work is preserved.
- No product code/migration/permission/lock is changed; no DB, OCI, Playwright,
  provider or Repository Full Gate execution, commit or push is claimed by
  this documentation step. Begin I.1 before asserting runtime compatibility.

## 11. I.1 Implementation Record

The [I.1 typed/storage record](../../slices/mybee_phase1_w80_ca00za9i1_typed_cancellation_and_storage.md)
tracks the implementation entered from `78f7c0f7`. It adds the separate frozen
cancellation request/preview/policy/authority/source contracts while preserving
the strict v2 models, bytes and deterministic identities. No new public route,
OA grant or runtime dispatcher is activated.

Storage-fit is resolved: the existing immutable EOS catalog JSON stores a typed
owner-only `template_definition.handler_policy`. Its normalized snapshot is
included in existing template/definition hashes. The frozen 46-item base/default
seed is unchanged; cancellation is a governed extension that can only reach
`ADMITTED_INACTIVE`. Explicit ACTIVE denial remains until the later admission.

Additive HR migration `2710_hr_leave_cancellation_contract` extends operation,
source and event-kind admission, binds compensation rows to the exact original
v2 ledger/receipt and requires complete RELEASE/USE_REVERSAL pairs atomically.
Old immutable protections remain in force. The required-migration readiness list
also includes 2710. Upgrade/replay tests derive predecessors and the pending
suffix from inventory; no public database was migrated or backfilled.

Typed shape/hash checks and SQL row constraints are not a human authority source.
EOS cumulative locking/approval/outbox and HR cumulative conservation/month
serialization/net-day reduction remain I.2/I.3. Public UI/recovery and actual
activation remain I.4. I.5/I.6 still require protected and installed acceptance;
parent A.9 stays `NOT_GRANTED` and Stage B `BLOCK`. See the linked record for
fresh test receipts and the final I.1 Gate status, not the historical design-only
claims in Section 10.

| Implementation progress | Current state |
|---|---|
| I.1 typed/storage foundation | CLOSED; 85 focused cases, 16 actual PostgreSQL cases, HR 754 and EOS 3,808 owner regression cases pass |
| I.2 EOS producer through independent approval | CLOSED owner boundary; preview/submit, independent approval/HR consent, cumulative locks, source/outbox and signed owner GET admitted; final owner Gates pass; see Section 14 |
| I.2A HR basis read and EOS dependency | CLOSED; actual PG/TLS, strict HR and EOS owner Gates pass; see Section 13 |
| I.3 HR compensation/net evidence | CLOSED; original-period compensation/net-day/month serialization and strict owner Gate; see linked I.3 record |
| I.4 public entry/recovery/admission | CLOSED owner-entry/configuration boundary; actual four-owner PG/signed TLS, HR/EOS owner Gates, immutable admission and focused browser proofs; see Section 15 |
| I.5 protected PostgreSQL gate | CLOSED protected owner component; 41 actual PostgreSQL cases and strict HR Gate 867 cases pass; see Section 16 |
| I.6A human authority provisioning | CLOSED protected authority/component; exact profiles/Role/Group, actual PostgreSQL and strict HR Gate; see Section 18 |
| I.6 installed/Full Gate and parent reconciliation | Signed installed r5 PASS after I.6B; I.6C deployment assertions pass in Full r4 test phase; overall r4 FAILS aggregate statement, independent EOS branch below floor. I.6D preserves bounded React/timeouts; I.6E test-only coverage hardening and complete r5 required; parent A.9 NOT_GRANTED |

## 12. I.2 Owner Read Dependency Finding

The [I.2 entry audit](../../slices/mybee_phase1_w80_ca00za9i2_owner_entry_audit.md)
confirms that existing EOS workflow/signoff/child-operation/outbox components
can be reused, but the owner-derived preview has an unimplemented cross-service
read dependency. EOS v2 source does not contain the HR-applied entitlement
period; HR resolves and persists it during original materialization. The current
HR balance API exposes current aggregates, not selected original receipt/event/
period bindings. AE-only attendance review is not an EOS owner read contract.

Do not fill the gap with cross-owner DB access, calendar-year inference or a
positive authority fixture. Before implementing I.2, review the audit's proposed
narrow I.2A typed HR cancellation-basis read and strict signed EOS consumer.
It reuses existing HR tables and adds no proposed process/queue/table. Its read
snapshot is not a quota reservation or a substitute for I.2 original-operation
serialization and I.3 month/ledger rechecks. The proposed name/operation is not
an implemented or admitted grant. I.2 remains incomplete; I.1 receipts and
inactive runtime protection remain unchanged. No new Gate or installed PASS is
claimed by this source audit.

## 13. I.2A Owner Read Implementation

The [I.2A record](../../slices/mybee_phase1_w80_ca00za9i2a_hr_basis_read_and_eos_dependency.md)
closes the technical owner-read implementation gap using existing HR tables,
a signed EOS-only typed route, a strict HTTPS consumer and current-OA/employee/
company/EOS-original-derived selectors. It creates no cancellation authority,
outbox event, reservation or restored balance. Actual PostgreSQL with loopback
TLS, strict HR owner Gate (799 passed, 99.632230%/98.633257%) and EOS owner Gate
(3,855 passed, 92 existing opt-in skipped) pass. All nine public snapshots remain
unchanged. I.2 is ready to resume; its own acceptance is not granted here.

There is no I.2A migration, new table, queue or process. Original v2 path/schema
bodies and all prior immutable locks/admissions remain unchanged. A new
versioned platform compatibility snapshot admits only the additive HR read
contract; its active alias is advanced without weakening historical checks.
Only the existing EOS-to-HR service grant gains the dedicated read scope.
Browser access, user authority profiles and cancellation ACTIVE remain closed.
At the I.2A exit, I.2 still needed its own approval/source/outbox verification;
that historical receipt did not close I.2 or parent A.9/Stage B.

## 14. I.2 EOS Workflow And Owner Source Implementation

The [I.2 implementation record](../../slices/mybee_phase1_w80_ca00za9i2_eos_cancellation_workflow.md)
now connects the I.2A read to owner draft/revision/preview, atomic explicit
submission, independent organizational approval and blocking HR consent.
Terminal approval serializes originals and counts all committed cancellations,
including undelivered sources, before appending the existing child/outbox.
The existing HR-only source GET explicitly declares v2/cancellation variants;
cancellation reads require signed service admission. New immutable source
admission preserves both original v2 models and the I.2A predecessor.

Actual OA/WC/EOS/HR PostgreSQL and signed TLS pass seven cases, with 28 schema
cleanup observations and unchanged public snapshots. The original leave and
cancellation both use actual organization/OA candidate resolution in the final
positive owner journey. Twenty-eight source-admission/historical regressions
pass. HR's source-admitted owner Gate passes 799 cases at
99.632230% statement / 98.633257% branch. The final EOS owner Gate passes all
five commands with 3,891 passed and 92 pre-existing opt-in skips, at 96.761258%
statement / 94.102564% branch. The affected schema/API/authorization Checkpoint
is complete at the owner/component scope; no repository-wide runner is claimed.
I.2 is CLOSED and I.3 is next. The linked record retains failed attempts and
the 6,127 source-file verification, rather than rewriting previous receipts.

This is an owner-component boundary, not installed OA PKI, Compose/Playwright,
HR balance restoration or Repository Full Gate acceptance. Catalog ACTIVE and
public cancellation remain denied until I.3/I.4; parent A.9 is NOT_GRANTED and
Stage B BLOCK. I.3 must reuse this admitted source and independently enforce
HR compensation, conservation, month serialization and net-day evidence.

## 15. I.4 Public Entry, Recovery And Configuration Closure

The [I.4 record](../../slices/mybee_phase1_w80_ca00za9i4_public_entry_audit.md)
closes typed AE/Web selection/review/explicit submission, actual HR receipt
inspection, audited same-event recovery and opt-in OA profiles. Additive EOS
migration 2584 extends the existing outbox with bounded append-only recovery
provenance; no new table/queue/process is added. Initial v1 admission is retained;
v2 also records the exact OA user-create enum addition. Unchanged READ packages
are re-bound across current Compose/OCI metadata without an NSL runtime/wheel/
compiler change or new selectable capability.

Final owner Gates pass all five commands: HR 860 cases at 99.483440% statement /
98.387097% branch; EOS 3,965 cases plus 92 existing opt-in skips at 96.765962% /
94.098169%. Signed actual OA/WC/EOS/HR PostgreSQL rechecks two public-entry and
ACK-loss/recovery cases with unchanged public snapshots and isolated cleanup.
Web unit regression passes 291, and four numbered mock-browser images verify
desktop/mobile presentation without being counted as installed acceptance.
After import-order/literal-only cleanup, 80 affected API regressions and the
signed PostgreSQL smoke pass again; prior failed receipts remain visible.

I.5 still requires its concurrent protected matrix. I.6 still requires current
clean-source OCI/installed OA/browser trust, real-traffic numbered Playwright/
DEBUG evidence and Repository Full Gate. Parent A.9 is NOT_GRANTED and Stage B
BLOCK; no earlier source, receipt or Full Gate is relabelled as that acceptance.

## 16. I.5 Protected PostgreSQL Closure

The subsequent [I.5 protected record](../../slices/mybee_phase1_w80_ca00za9i5_actual_postgres_protected_gate.md)
closes the concurrent component matrix against unchanged product baseline
`dd5b9e2e`. Seven new cases prove both lock orderings of cancellation versus
month close, entitlement debit and original redelivery, plus abrupt process
loss after commit/before ACK and two fresh-process replays. Actual PostgreSQL
`pg_blocking_pids()` observations are mandatory; thread timing alone is not proof.

Re-executing I.1-I.5 yields 41 PASS/no skips, including cumulative cancellation,
multi-date rollback, original-period expiry, explicit reopen/net-day refresh,
independent WC approval/HR consent, public AE signed delivery, ACK-loss redrive,
cross-scope and current-OA revocation. The canonical HR owner Gate passes 5/5,
867 cases/no skips at 99.483440% statement and 98.387097% branch. Floors remain
98%/96%, with no new exclusions or merged supplemental coverage.

All nine public inventory hashes, public row digests and non-system schema
lists match before/after. Existing isolated-schema cleanup is asserted. No
product handler, table, migration, process, queue, grant or admission is changed;
old v2 contracts and immutable artifacts remain intact. Failed initial observer/
envelope test-harness receipts are preserved; the product checks were not relaxed.

These are actual four-owner PostgreSQL/signed-source component proofs, not
installed OA browser/session PKI or OCI/Compose acceptance. I.6 still owns those
proofs, numbered Playwright/DEBUG evidence and Repository Full Gate. Parent A.9
remains NOT_GRANTED and Stage B BLOCK. No commit or push is performed by I.5.

## 17. I.6 Installed Entry Authority Finding

The [I.6 entry audit](../../slices/mybee_phase1_w80_ca00za9i6_installed_entry_authority_audit.md)
at `a3396cd8` identifies a fresh-Tenant human provisioning gap before image or
browser execution. The public HR catalog freezes `hr:document:submit` as the
requester action, but no admitted user-create profile grants it. There is also
no explicit HR-consent profile combining `hr_approver` and `approval:consent`.
Fresh Tenant Role administration refuses those new scopes; directly authoring
membership scopes, borrowing an unrelated reviewer profile or weakening the
definition action is not an installed product solution.

An actual isolated OA PostgreSQL owner-command probe successfully provisions the
Tenant, five existing user profiles and a supported Role control. Four HR Role
scope attempts return typed 403 refusals with unchanged authorization snapshots.
The generated schema is removed and all nine public inventories are unchanged.
This is a diagnostic component receipt, not a public-AE/installed approval PASS.

Review the proposed narrow I.6A human-authority provisioning contract, reusing
existing profiles, Role/Group/session stores and current OA/SoD boundaries.
Resume I.6's signed installed journey and Repository Full Gate only after that
entry contract is closed. No product policy, migration or immutable lock is
changed by this audit. I.6 and parent A.9 remain NOT_GRANTED; Stage B is BLOCK.

## 18. I.6A Human Authority Provisioning Closure

The [I.6A corrective record](../../slices/mybee_phase1_w80_ca00za9i6a_hr_authority_provisioning.md)
closes the entry defect through opt-in `HR_DOCUMENT_REQUESTER` and
`HR_CONSENT_APPROVER` profiles and seven exact reviewed Tenant-delegable actions.
Existing accounts use audited Role/Group commands with current OA/session
invalidation, not direct membership injection. Ordinary/admin and previous
profiles are unchanged. Actual uppercase Tenant/employee testing also exposes
and corrects a repository lookup defect: only Role/Group keys are normalized
to lowercase; Tenant/subject keys retain exact identity. No migration is needed.

Public AE -> signed OA HTTPS/actual OA-WC PostgreSQL checks pass both protected
cases, including login subset restriction, requester-excluded SoD, concurrent
claim, revocation, suspension and replay/reconnection. OA owner Gate passes
5/5, 1,484 cases with 19 existing opt-in skips at 96.856884%/94.818304%.
Strict HR Gate passes 5/5, 867/no skips at 99.483440%/98.387097%, retaining
98%/96% floors and the same exclusions without supplemental merging. All nine
public row/structure/schema observations remain unchanged and residue is zero.

An additive immutable compatibility/admission/activation/rollback set records
exactly two OA enum additions; historical bytes and EOS/HR APIs, signed service
grants and NSL/READ release identities remain unchanged. Both OCI context paths
include the new files; real temporary staging and 30 packaging/admission tests,
11 React tests, typecheck and production build pass. This is protected component
evidence, not installed browser/session-PKI or approval-to-HR effect acceptance.

I.6 is now eligible to resume current-source OCI/Compose, numbered Playwright/
DEBUG and Repository Full Gate. Its original failed-entry audit remains intact.
No I.6 installed PASS, parent A.9 closure, Stage-B admission, commit or push is
performed by I.6A.
