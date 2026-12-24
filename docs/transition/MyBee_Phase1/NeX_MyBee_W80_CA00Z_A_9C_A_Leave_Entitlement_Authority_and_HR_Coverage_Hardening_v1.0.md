# W80-CA00Z-A.9C-A Leave Entitlement Authority And HR Coverage Hardening v1.0

## Status And Scope

- Date: `2026-12-24`
- Contract: `MANUAL_SOURCE_IMPLEMENTED_AUTOMATED_SOURCES_DEFERRED`
- HR coverage acceptance: statement at least `98%`, branch at least `96%`.
- Parent `.9C`, installed activation and Stage-B entry remain open/blocked.

This amendment separates authenticated HR entitlement issuance from approved
leave consumption. It defines the missing product contract and hardens existing
HR behavior through owner tests. Defining the contract does not activate a new
API, grant a live permission, migrate a database or admit legacy balances.
Statutory entitlement calculation, payroll and a full HR policy engine remain
outside this boundary; no automatic annual-leave formula is invented here.

Subsequent implementation is recorded in
[A.9C-B](../../slices/mybee_phase1_w80_ca00za9c_b_entitlement_api.md).
It admits manual HR-owner ISSUE/OPENING_BALANCE and ADJUST/CORRECTION with fresh
OA/EOS authority, existing receipt/ledger reuse and actual PostgreSQL evidence.
Source/policy references in that command are audit attestations by the HR
decision maker, not external policy/import authentication. POLICY_GRANT and
VERIFIED_IMPORT remain unadmitted pending verified owner adapters. The original
contract below describes the wider boundary, not completed automatic accrual.

## Ownership And Authority

HR owns the immutable entitlement ledger and its conservation rules. OA owns
current user/service authorization; EOS owns verified employee/company/history
and approved policy/document evidence. WC routes human decisions but does not
mint entitlement. AE derives the actor/tenant from the session and presents
commands; Web cannot submit an authority receipt or arbitrary ledger event kind.

Canonical commands are `HR.LEAVE_ENTITLEMENT.ISSUE` and
`HR.LEAVE_ENTITLEMENT.ADJUST`, separate from `HR.LEAVE.REQUEST`. Explicit OA
actions are `hr:leave-entitlement:issue` and `hr:leave-entitlement:adjust`.
The manual variant is now registered by A.9C-B with owner APIs and service
trust. User-role provisioning is still explicit and required before use;
neither Tenant Admin nor an HR-looking display role implicitly grants them.

Every new command requires active, fresh OA authorization and an explicit
company scope, verified employee identity/effective company membership from EOS,
and an admitted HR policy or owner-verified opening-balance/import decision.
An ordinary leave approver cannot grant themselves credits by approving leave.
Bulk imports use the same per-employee authority/atomic command, not direct SQL.
Unproven mappings, history, issuer, policy, evidence or scope fail closed.

## Command And Evidence Contract

An immutable command binds tenant, company UUID, employee subject, leave class,
entitlement period, effective date, exact integer minutes, source kind
(`POLICY_GRANT`, `OPENING_BALANCE`, `VERIFIED_IMPORT`, `CORRECTION`), source
reference/revision/hash, policy version/hash, actor, reason and idempotency key.
HR resolves source authority from the owner; caller-supplied hashes bind content
only and are not proof of approval. Receipt freshness is separate from stable
business semantics, so renewed authority does not create another credit.

`ISSUE` appends a positive CREDIT. `ADJUST` appends a signed delta with a reason
and a prior authoritative event reference. Zero, fractional, ambiguous units,
cross-company references and unverified legacy event references are rejected.
No UPDATE/DELETE of credits, receipts or consumed leave is allowed. Correcting
an issued amount uses compensating append-only events and preserves the full
chain. An external import must not double-count a previous opening balance.

HR uses the existing receipt and `hr_leave_balance_event` storage. A distinct
source schema must identify authenticated entitlement authority and bind its
issuer, source evidence and decision-time authorization. Current migrations
2705/2708 restrict receipt operation/source values; a subsequent additive
migration is required to admit those values and protect tenant/source identity
and uniqueness. Do not relabel old rows or disable immutable triggers. No new
table, queue, worker, process or entitlement shadow ledger is proposed.

## Atomicity, Time And Replay

Within one transaction, lock tenant/company/employee/leave-class, reload proven
events, deduplicate the source/command and check conservation at every affected
effective-date boundary, including future reservations and use. A future grant
cannot fund past leave; a debit cannot invalidate already reserved/used leave.
Receipt and ledger events commit together. Identical replay returns the same
receipt; changed semantics under the same identity conflict without mutation.
Current caller admission still applies to replay; stored authorization facts
are not reinterpreted as a current human permission grant.

Only receipts admitted under the new entitlement source schema can fund
installed leave. Legacy CREDIT/ADJUST remains immutable, visible as unproven
history where authorized, and cannot silently contribute to usable balance.
Verified migration/import needs a new owner-authorized reconciliation command
that explicitly prevents counting both legacy and admitted amounts.

## Verification And Resume Order

1. Review this contract before implementing entitlement APIs/source admission.
2. Harden current HR API denial, malformed input, authority, replay, conflict,
   storage failure, privacy and rollback paths; no coverage exclusions or
   test-only product shortcuts. Remove unreachable duplicate branches only when
   source review proves an exhaustive prior validator already rejects them.
3. Run the complete HR owner Slice Gate with explicit `--statement-min 98`
   and `--branch-min 96`, including actual PostgreSQL where required. Preserve
   all other service thresholds and the two-owner-lane Checkpoint topology.
4. Implement admitted entitlement issuance/adjustment in a subsequent approved
   boundary, with actual PostgreSQL contention, temporal conservation,
   compensation, revocation, replay/restart and zero-residue checks.
5. Resume positive leave consumption and `.9C` closure, reconcile EOS branch
   coverage, then run the planned Checkpoint. Do not equate HR coverage success
   with installed entitlement activation or parent closure.

Test doubles may exercise HTTP routing and explicit database failures, but are
labelled component evidence. Actual PostgreSQL uses verified test identities,
generated schemas and cleanup; no dev/public business seeding. Existing
hash-only day/monthly paths remain compatibility evidence, not signed installed
authority. No DGX or Playwright run is required for this coverage boundary.
