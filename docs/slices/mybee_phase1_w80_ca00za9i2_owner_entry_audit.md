# W80-CA00Z-A.9I.2 EOS Cancellation Owner Entry Audit

- Date: `2026-12-29`.
- Status: `ENTRY_AUDIT_COMPLETE_I2A_CLOSED_I2_RESUME_READY`.
- Source base: `78f7c0f7c8ef630c6bf96bac23ee2b6023f221e1`, with the uncommitted
  [I.1 foundation](mybee_phase1_w80_ca00za9i1_typed_cancellation_and_storage.md)
  retained unchanged.
- Parent A.9: `NOT_GRANTED`; Stage B: `BLOCK`.
- This is an entry finding and proposed prerequisite, not I.2 completion or an
  activated cancellation path. No product code or migration is changed here.

## Requested Slice

[A.9I](../transition/MyBee_Phase1/NeX_MyBee_W80_CA00Z_A_9I_Governed_Leave_Cancellation_and_Balance_Restoration_Contract_v1.0.md)
I.2 composes owner-derived draft/preview/submit, independent organizational
approval and mandatory HR consent, followed by an immutable cancellation source
and existing outbox event. It must prove current OA/SoD, unchanged original
leave and cumulative safety for distinct cancellation requests.

## Source-Backed Reuse

| Existing component | Reuse and constraint |
|---|---|
| [Electronic document repository](../../services/nex-eos/nex_eos/electronic_approval_documents.py) | Immutable revisions, owner/CAS checks, explicit submit and terminal decision. Cancellation definition remains inactive in I.1; do not force ACTIVE in test input to claim a public path. |
| [Electronic workflow](../../services/nex-eos/nex_eos/electronic_approval_workflow.py) | Current policy, organizational candidates, selected APPROVAL stages and blocking AUTHORITY_ROLE consent. Cancellation must additionally require independent APPROVAL and hr_approver CONSENT; manual selection cannot remove either. |
| [Document signoff finalizer](../../services/nex-eos/nex_eos/document_signoff.py) | Terminal case/document change and electronic observer run in the same EOS transaction. Rejection must not produce a cancellation source. |
| [HR effect observer/source](../../services/nex-eos/nex_eos/hr_approval_effects.py) | Reuse the child-operation/outbox ownership and source lineage verification, not the v2 schema as an implicit new-kind catch-all. |
| [Business transaction coordinator](../../services/nex-eos/nex_eos/business_transactions.py) | Existing child-operation idempotency and reference-only HR event. Its event builder currently validates only HrEffectAuthority v2; cancellation requires explicit schema dispatch. |
| [HR outbox transport](../../services/nex-eos/nex_eos/hr_outbox_transport.py) | Existing signed delivery and exact ACK identity checks. ACK supplies a receipt reference, not an entitlement period or original ledger projection. |
| [HR source protection migration](../../database/nex-eos/migrations/2582_eos_hr_effect_delivery.sql) | Existing immutable hr_effect_authority result and HR outbox identity protection; preserve both when extending the explicit schema dispatcher. |

These are reusable product components, not justification for inventing the HR
facts needed by the new preview.

## Initial Blocking Owner Read Boundary

The original v2 [HrEffectAuthority](../../services/_shared/nex_runtime/hr_effect_contracts.py)
proves an EOS-approved leave effect, but contains no HR entitlement-period
fields. This is intentional: the [HR verified consumer](../../services/nex-hr/nex_hr/verified_approval_effects.py)
resolves the period from the proven HR ledger when applying the effect, then
persists that period on the HR receipt alongside RESERVE and USE.

The current [leave balance API](../../services/nex-hr/nex_hr/approval_effect_api.py)
allows EOS to read a balance. Its [get_balance implementation](../../services/nex-hr/nex_hr/leave_entitlements.py)
and [proven_balance projection](../../services/nex-hr/nex_hr/leave_ledger.py)
return current aggregate minutes, event count, as_of and proven-entitlement
basis. They do not expose a selected original effect's receipt, original ledger
bindings or historical entitlement period. They are not a cancellation basis.

The existing [attendance projections](../../services/nex-hr/nex_hr/attendance_projection_api.py)
are authenticated AE browser-review paths, restricted to nex-ae-api. EOS must
not impersonate AE or reuse that UI projection as an owner-service authority
receipt. No installed EOS-to-HR typed original-effect/cancellation-basis read
route was found in the current HR API inventory.

Consequently I.2 cannot yet obtain all required preview facts through an
admitted owner boundary. A published EOS event alone does not supply these
fields; delivery lag also cannot be mistaken for an invalid original.

Forbidden shortcuts:

- EOS opening an HR database session or importing an HR SQL repository;
- deriving the entitlement period from calendar year or current balance;
- treating EOS approval or a published outbox marker as the original HR ledger;
- accepting employee/company/period/receipt from Browser input;
- injecting a fabricated positive basis in an installed journey or enabling
  cancellation ACTIVE to make a test pass.

## Prerequisite Reviewed For I.2A

Recommended name: `W80-CA00Z-A.9I.2A: HR Cancellation Basis Read Contract and EOS
Owner Preview Dependency Closure`. The user subsequently approved this narrow
prerequisite. Its [implementation and fresh evidence](mybee_phase1_w80_ca00za9i2a_hr_basis_read_and_eos_dependency.md)
are recorded separately; this initial audit is not an I.2 completion receipt.

1. Define a separate typed, bounded HR owner read query/result. Proposed
   operation identity: `HR.LEAVE_CANCELLATION_BASIS.RESOLVE`. Keep the planned
   public `HR.LEAVE_CANCELLATION.PREVIEW` identity unchanged.
2. EOS first verifies the original approved document/effect and current active
   employee/company/OA authority. It derives scope and exact effect/hash
   selectors server-side. Browser input remains the I.1 request only.
3. HR reads its existing receipt, proven entitlement, original RESERVE/USE and
   relevant month-close history in one consistent read-only snapshot. Validate
   exact tenant/company/employee/class/document/revision/effect/hash and prior
   event bindings. No source authority or ledger row is created by this read.
4. Return original receipt/event identities and hashes, original entitlement
   period, source-application state and affected month state, bound to the
   query hash and a bounded observation time/expiry. At most the request's 366
   unique targets may be resolved; do not scan unlimited tenant history.
5. Distinguish a valid EOS source awaiting original HR delivery from a foreign,
   malformed or conflicting original. Missing/unavailable dependencies must
   never yield ready_to_submit=True or an assumed OPEN month.
6. Add a strict signed EOS-to-HR consumer and restricted owner route using the
   existing trust/admission mechanisms. Review the precise read action and
   caller grant before installation; do not extend a generic admin role or
   make the route available to Browser callers.
7. Keep EOS and HR cumulative checks independent. EOS must still lock original
   business operations and count all COMMITTED cancellation authorities,
   including undelivered ones. The HR read is not an EOS quota reservation.
8. Reuse the existing tables, processes, outbox and source protections. Audit
   bounded lookup/index support before deciding whether an index-only additive
   migration is necessary. No new table/queue/process is proposed.

An OPEN read snapshot is not a cross-service transaction guarantee: a subsequent
month close may still prevent I.3 materialization. I.2 rechecks the basis at
submit and terminal approval; I.3 independently locks/rechecks and reports
unapplied/blocking status without a false restored-success ACK.

## Verification And Resume

The prerequisite should prove original application pending/applied, proven
historical period, partial/multi-day selection, closed/reopened month,
malformed/tampered/expired response, signed caller/scope, cross-tenant/company
denial and zero writes. Use actual HR/EOS PostgreSQL with isolated schema
cleanup and unchanged public snapshots; component inputs are not installed
authority. Keep HR >=98% statement / >=96% branch and unchanged v2 tests/locks.

After that prerequisite, resume I.2 as one Slice: owner preview/draft validation,
fresh submit, immutable independent approval/HR consent, stable original locks,
cumulative remaining quantities and atomic cancellation child source/outbox.
Run its planned affected schema/API/authorization Checkpoint. I.3/I.4 remain
required for compensation and public activation; do not activate early.

This audit performed source reads and documentation checks only. No PostgreSQL
mutation/probe, fresh regression/Checkpoint/Full Gate, Docker/OCI/Playwright,
provider call, permission grant, commit or push was performed. I.1's historical
receipts remain preserved at their original source/scope, not relabelled as a
fresh I.2 PASS.

## Subsequent I.2A Execution

I.2A now implements the typed HR read, signed EOS-only route, strict EOS
consumer and owner selector composition, using existing storage and factories.
Actual OA/WC/EOS/HR PostgreSQL and loopback TLS pass; strict HR and EOS owner
Gates pass. The linked record preserves failures,
snapshot/admission changes and exact evidence levels. I.2 approval/source/outbox
implementation is not resumed or declared complete by this prerequisite; it may
now resume as the next separately verified Slice.

## Subsequent I.2 Implementation

The [separate I.2 record](mybee_phase1_w80_ca00za9i2_eos_cancellation_workflow.md)
now documents the implemented owner workflow, cumulative locks, source/outbox
and signed source API admission. This initial audit and I.2A's historical
receipts are preserved at their original scope; final owner verification and
I.3 handoff are recorded in the new implementation record, not inferred here.
