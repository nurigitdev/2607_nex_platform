# W80-CA00Z-A.9I Governed Leave Cancellation And Balance Restoration Contract

- Date: `2026-12-29`.
- Status: `DESIGN_RECONCILED_IMPLEMENTATION_NOT_STARTED`.
- Parent: `W80-CA00Z-A.9`, original acceptance item 9.
- Source reviewed: `618f584b89aa42f388746f6c12fb0d4573fd7a0b`; executable
  sources remain identical to `b7ff5c45`. Existing uncommitted acceptance
  test/document supplements are retained, not reverted.
- Parent installed acceptance: `NOT_GRANTED`; Stage-B entry: `BLOCK`.
- This is an additive controlled amendment. It does not change old receipts,
  admitted contracts, database rows, permissions or immutable lock bytes.

## 1. Scope And Source Findings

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
| A.9I.6 | Extend existing H.4/G installed acceptance; parent matrix reconciliation | Real signed/public approval-to-HR cancellation, numbered Playwright/DEBUG evidence, restart/redrive, current-source OCI and Repository Full Gate; no blanket parent closure |

Proceed one Slice at a time. At I.2 run affected schema/API/authorization
Checkpoint; at I.5 run the protected PostgreSQL and strict HR Gate before an
installed run. Final quality retains canonical two-lane execution, repository
96%/94% and HR 98%/96%, without exclusions, merged supplemental coverage or
weakened locks. No DGX provider is needed. Clean-source commits/image promotion
and any push remain separate from this documentation task.

## 9. Acceptance And Parent Handoff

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

## 10. Documentation Verification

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
