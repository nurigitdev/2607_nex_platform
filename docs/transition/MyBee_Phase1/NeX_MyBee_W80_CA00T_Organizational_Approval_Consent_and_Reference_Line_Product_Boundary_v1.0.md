# NeX MyBee W80-CA00T Organizational Approval, Consent, and Reference Line Product Boundary v1.0

**Status:** COMPLETE / AS-BUILT FROZEN

**Predecessors:** W80-CA00N, W80-CA00S.8B v1.1

**Entry finding:** The installed W80-CA00S.8B journey exposed that the shared
approval-stage model cannot represent an organizational approval ladder and a
finance authority gate without assigning a false organization position or
colliding with the existing per-position uniqueness rule.

**Boundary:** document draft and policy preview -> immutable line revision ->
ordered approval and consent execution -> non-blocking reference delivery ->
rejection or finalization -> immutable replay and resubmission lineage

**Database migration:** Required. The existing approval-stage constraints must
be reconciled before finance, HR, or another functional authority is admitted
as a first-class consent participant. Existing WC JobQueue, human claim,
generalized wait/event, outbox/inbox, and decision evidence remain in use. No
new queue or second approval engine is admitted.

## 1. Purpose

MyBee needs three distinct human participation lines on one business document:

1. an organizational `APPROVAL` line that follows the requester's leadership
   hierarchy and amount/risk policy;
2. a blocking `CONSENT` line for functional authorities such as HR, accounting,
   finance, legal, or security; and
3. a non-blocking `REFERENCE` line for notification and read visibility.

The current model treats every blocking participant as an organization
position. That is valid for `PART_LEAD`, `TEAM_LEAD`, `GROUP_LEAD`, and `CEO`,
but not for a role pool such as `finance_approver`. Reusing a fake position or a
scenario-specific fixture would couple business authority to test data and
would make later document types increasingly unsafe.

This amendment freezes a product-level line taxonomy, policy composition,
authority validation, persistence, WC routing, rejection/resubmission, and UI
contract. It applies to Project applications, Business Proposals, leave and
other electronic-approval documents, initial Project Budgets, and future
catalog document types. It does not introduce document-specific queues or
Tenant-specific approver dictionaries.

## 2. Authority and Precedence

This document has controlled precedence as follows:

- W80-CA00N remains authoritative for the organizational approval ladder,
  requester-relative route, Korean presentation, and maker/checker rules.
- This amendment takes precedence where W80-CA00N models only one approval
  line. It adds separate consent and reference lines without weakening the
  organizational ladder.
- W80-CA00S.8B v1.1 remains authoritative for ProjectBudgetIntent, composite
  Project approval, and atomic initial Budget activation.
- The W80-CA00S.8B phrase `finance stage` is reclassified as a mandatory
  `CONSENT` gate in the same composite case. It is not an organizational
  approval position and does not create a second initial Budget approval case.
- EOS owns document, policy, immutable line revision, and finalization facts.
- OA remains the identity, organization, Role/Group, active-principal, and
  effective-authorization SoR.
- WC owns routed human work, atomic claim, decision, delivery, and ACK evidence.
- AE provides the protected facade and user-facing projections. The browser
  never authors Tenant, Company, authority, policy, or final routing facts.

W80-CA00S.8B.7 must not claim installed closure until the required CA00T
foundation is implemented and the composite Project/Budget journey is replayed
through the new line model.

## 3. Canonical Line Taxonomy and Limits

### 3.1 APPROVAL

`APPROVAL` is the sequential organizational decision line.

- The requester is displayed as the originator but is not a decision stage.
- The visible line contains at most five people including the requester.
- Therefore one case contains at most four approval decision stages.
- The canonical ordinary hierarchy is
  `PART_LEAD -> TEAM_LEAD -> GROUP_LEAD -> CEO`.
- Requester-relative derivation removes the requester's own level and every
  lower level.
- A missing optional lower organization level may be skipped only when fresh
  organization authority proves it does not exist.
- A missing mandatory upper authority fails closed.
- The requester cannot approve or consent to the requester's own document.

The approval limit is independent from the consent and reference limits.

### 3.2 CONSENT

`CONSENT` is a blocking functional-authority line.

- A case contains at most five consent gates.
- Each gate resolves either one direct principal or one authority-role pool.
- Examples include `hr_approver`, `finance_approver`, `legal_reviewer`, and a
  future security or compliance authority.
- A direct principal receives a dedicated WC item.
- A role pool exposes one claimable WC item; the first valid atomic claim binds
  the work to one principal.
- After a successful claim, another pool member cannot take over the same work
  unless a future explicit reassignment contract is approved.
- Consent is a human authority decision. An Agent may provide advisory evidence
  but cannot satisfy a mandatory consent gate.
- Rejection by a mandatory consent gate prevents document finalization.

Consent roles are stable policy identities, not organization position values.

### 3.3 REFERENCE

`REFERENCE` is a non-blocking notification and read-visibility line.

- A document contains at most five references.
- References may be policy-derived or manually selected from active,
  same-Tenant principals.
- Reference delivery does not create an approval or consent decision.
- A reference recipient cannot approve, reject, or block the case by virtue of
  being a reference recipient.
- Optional read acknowledgement is evidence only and is never a finalization
  prerequisite.
- Reference delivery reuses the WC outbox/inbox delivery boundary rather than
  a claimable human work item.

### 3.4 Combined execution ceiling

The originator is not an executable gate. The maximum executable blocking plan
is four approval gates plus five consent gates. A policy that would produce
more than nine blocking gates fails before submission. References are outside
the blocking plan and retain their separate five-person limit.

## 4. Policy-Driven Automatic Composition

EOS composes a line preview from authoritative inputs:

- Tenant and Company;
- document catalog definition and revision;
- document type and business operation;
- total amount and currency;
- risk and control attributes;
- Project and initial-Budget context where applicable;
- requester organization, position, and active memberships;
- effective approval, consent, and reference policy revisions; and
- effective OA authority at the preview time.

Amount thresholds and document mappings are versioned policy data. Product
code must not contain Tenant IDs, employee numbers, fixed amounts, fixed
Project counts, or scenario-specific approver lists.

The following default semantics apply:

- Business proposals derive the organizational approval line from amount/risk
  policy and the requester-relative organization ladder.
- Leave and HR documents may add mandatory HR consent according to the catalog
  definition and policy.
- Spending proposals, accounting documents, and positive initial Project
  Budgets may add accounting or finance consent according to policy.
- Project initial Budget finance authority is a consent gate in the same
  composite Project approval case.
- Reference defaults may select same-team members or policy-designated
  recipients, but the final line remains explicit and hash-bound.

Policy computes one deterministic `execution_order` across blocking approval
and consent gates. The UI continues to present separate lines. Policy may place
consent before organizational approval, before the final organizational
approver, or after organizational approval but before finalization. The
placement and reason are frozen in the line revision; runtime code never
reorders gates heuristically.

## 5. Manual Change Boundary

Before submission, an authorized requester may review and modify the proposed
lines within the admitted policy boundary.

Permitted changes include:

- selecting a different active principal from an admitted candidate set;
- adding an optional higher approval stage;
- adding optional consent or reference recipients;
- reordering entries only when the active policy marks the entries reorderable;
- removing an optional reference recipient; and
- recording a bounded reason for a material manual change.

The requester cannot:

- remove or bypass a mandatory approval or consent gate;
- lower the highest approval stage required by amount/risk policy;
- select the requester as approver or consent actor;
- select inactive, cross-Tenant, unauthorized, or out-of-scope principals;
- convert a blocking consent gate into a reference recipient;
- exceed a line limit;
- alter policy-owned Tenant, Company, document, Project, amount, or authority
  context; or
- submit a stale preview after policy, organization, document, amount, or
  authority changes.

The server returns a typed diff between the automatic line and the requested
line. Mandatory entries are visibly locked. Final admission and hashing occur
on the server after fresh OA and EOS validation.

## 6. Immutable Revision and Hash Contract

Draft lines remain editable. Explicit submission creates an immutable line
revision bound to the exact document revision.

The frozen revision contains at least:

- line revision ID, schema version, and semantic hash;
- document kind, document ID, document revision, and document hash;
- policy IDs, revisions, and policy hashes;
- requester identity and organization-authority revision/hash;
- separate ordered `APPROVAL`, `CONSENT`, and `REFERENCE` entries;
- direct-principal or authority-role-pool resolution mode;
- blocking `execution_order` and consent placement;
- mandatory/optional and manually changed flags;
- manual-change reason where required;
- authority references and authority snapshot hashes; and
- creation actor and timestamp.

The semantic hash uses one domain-separated canonical representation:

```text
domain = EOS-ORGANIZATIONAL-APPROVAL-LINE-REVISION-V1
```

Entry IDs, order, line type, principal/role identity, placement, mandatory
state, policy identity, document identity, and bound authority hashes all
participate in the hash. Display names and localized labels do not.

Submitted revisions are append-only. No decision, claim, delivery, or policy
change mutates the frozen line. Exact replay returns the same revision and
case. A conflicting replay fails closed. Policy or authority drift before the
first decision requires cancellation or rejection according to policy and a
new submission; it is never repaired silently.

## 7. Persistence and Migration Decision

The current stage schema applies one organization `position_type` and one
per-policy position uniqueness rule to every blocking participant. CA00T must
remove that accidental coupling.

The migration must implement these product invariants:

1. blocking policy entries carry an explicit `line_type` of `APPROVAL` or
   `CONSENT`;
2. organization position is required only for organizational approval entries;
3. consent entries use a direct-principal selector or authority-role selector;
4. organization-position uniqueness applies only inside the approval line;
5. line-local order and global blocking `execution_order` are distinct;
6. database checks enforce four approval decisions, five consent gates, and
   nine total blocking gates;
7. default reference policy and frozen reference participants are stored
   separately from claimable decision stages; and
8. existing policy and case rows remain readable through an `APPROVAL`
   compatibility interpretation without rewriting historical evidence.

The exact table/column migration is finalized by the source-backed Slice, but
the implementation may not preserve the old constraint by inventing positions,
overloading `authority_role`, or encoding arrays in an opaque JSON shortcut.
New persistence, if required, belongs to EOS policy/case ownership. WC keeps
its existing work, claim, outbox/inbox, and decision stores.

## 8. OA Authority Contract

OA supplies fresh authorization at the following boundaries:

1. automatic preview composition;
2. candidate search and manual line validation;
3. explicit submission and line freeze;
4. WC route and role-pool claim;
5. every approval or consent decision; and
6. EOS finalization.

The effective authority combines active identity, Tenant membership,
organization position, Role/Group grants, Project entitlements when required,
and active Platform grants. Browser-provided scopes are never authoritative.

Direct selection requires that the exact principal remain active and retain
the required scope. Role-pool claim requires fresh membership in the exact
authority role. Revocation, suspension, organization transfer, Project
entitlement loss, or SoD conflict invalidates a pending claim or decision.
Cross-Tenant selection and claim always fail closed.

## 9. WC Routing and Decision Contract

WC receives the immutable case and line revision, not an unverified browser
list.

- Blocking gates route strictly by frozen `execution_order`.
- A later gate remains unavailable until every earlier mandatory gate is
  approved/consented.
- Direct gates route to the resolved principal.
- Role-pool consent gates are atomically claimable by one currently authorized
  principal.
- Claim, decision, ACK, retry, lease expiry, and restart reuse the existing WC
  generalized work and delivery mechanisms.
- Reference entries publish non-blocking inbox notifications after submission.
- Reference ACK loss may retry delivery but cannot delay a blocking gate or
  finalization.
- Duplicate delivery and exact replay return existing evidence.

An approval or consent rejection is a terminal decision for that case. Pending
later gates are cancelled or made non-claimable, while their frozen line
entries remain historical evidence. A reference recipient has no rejection
operation.

## 10. Rejection, Correction, and Resubmission

Business-document rejection follows append-only case semantics:

- the rejected case and every decision remain immutable;
- a requester may copy or revise the owning business document only through its
  admitted correction contract;
- correction creates a new document revision;
- a new preview uses current policies and fresh OA authority;
- resubmission creates a new line revision and approval case;
- old pending work cannot satisfy the new case; and
- exact retries of the same resubmission identity are idempotent.

Existing accounting correction re-entry remains governed by its narrower
VoucherCandidate contract. It may create a new active wait and Candidate
revision, but never reopens an immutable rejected accounting case.

Required rejection reasons remain bounded, owner-visible business evidence.
Internal exceptions, raw tokens, and diagnostic payloads are excluded from the
business reason.

## 11. UI and API Contract

### 11.1 Draft and preview

The proposal/document editor presents three clearly separated sections:

1. `결재선`: fixed originator followed by ordered approval decision entries;
2. `합의선`: ordered mandatory and optional consent entries; and
3. `참조선`: non-blocking reference recipients.

Each section displays its own counter and limit. Mandatory entries are locked,
manual entries are identifiable, and unavailable candidates are not silently
substituted. Search results show account, display name, organization, position
or functional role, and active state without exposing UUIDs.

The preview explains why an entry exists using user-facing reason codes such as
organization hierarchy, amount threshold, document policy, HR consent, or
finance consent. Raw policy JSON and internal role names are not the default
presentation.

### 11.2 Submission and progress

Submission binds the exact document and line hashes. The user sees separate
line status and one coherent ordered progress projection. Only the current
blocking gate exposes an action. References show `전달됨` or `읽음`, never
approval controls.

### 11.3 Inbox and decision detail

Approval/consent inbox details show:

- document title, requester, Project, amount, currency, and attachments when
  applicable;
- the full frozen three-line projection;
- the current actor's authority and required action;
- previous blocking decisions and reasons;
- rejection-reason input when rejecting; and
- no raw JSON, UUID-only identity, or internal command name.

Role-pool work shows an explicit `담당하기` action before approve/reject. A
reference notification contains no claim or decision action.

## 12. Project and Initial Budget Reconciliation

For a Project application with a positive initial Budget:

- the requester-relative committee/leadership route is the `APPROVAL` line;
- required `finance:budget:approve` human authority is a `CONSENT` gate;
- optional Expert Agent analysis remains advisory evidence;
- all mandatory approval and consent gates belong to one immutable case and
  bind the exact Project application/Budget intent revision;
- final EOS activation occurs only after every mandatory gate succeeds;
- Project activation and detailed initial Budget authority remain atomic; and
- no second initial Budget BUSINESS_FORMAL case is created.

This classification removes the need to assign `EMPLOYEE` or another fake
position to finance authority. Later Budget increases and transfers continue
to use their own approved business workflow and may compose approval and
consent lines under the same product model.

## 13. Productization Prohibitions

Implementation and tests must not introduce:

- Tenant-, employee-, Project-, amount-, or document-specific dictionaries;
- fake organization positions for functional authority;
- M1, demo, Golden, or live-journey business values in product code;
- a second approval queue or document-specific worker;
- direct database mutation in smoke code;
- browser-authored authority or final line order;
- test-only auto-approval hidden behind a product endpoint; or
- a fallback that converts unavailable mandatory consent into reference.

Tests must use multiple Tenants, organization depths, document types, amounts,
currencies, direct principals, and role pools. Fixtures may seed authoritative
input data, but may not execute product behavior or bypass public contracts.

## 14. Slice Plan

### W80-CA00T.1: Source and Migration Contract Closure

**Status:** COMPLETE

- inventory EOS policy/case constraints and WC consumers;
- finalize compatibility interpretation and migration shape;
- add explicit line-type, order, and database-limit checks;
- prove historical approval-only rows remain readable.

As-Built evidence:
[`docs/slices/w80_ca00t_1_source_and_migration_contract_closure.md`](../../slices/w80_ca00t_1_source_and_migration_contract_closure.md).

### W80-CA00T.2: Policy Composition and Immutable Line Revision

**Status:** COMPLETE

- implement policy-driven approval, consent, and reference composition;
- add server-side manual-change validation;
- persist immutable line revision and semantic hash;
- prove replay, stale preview, and conflict behavior.

As-Built evidence:
[`docs/slices/w80_ca00t_2_policy_composition_and_immutable_line_revision.md`](../../slices/w80_ca00t_2_policy_composition_and_immutable_line_revision.md).

### W80-CA00T.3: OA Candidate and Authority Resolution

**Status:** COMPLETE

- resolve organization approvers, direct consent principals, and role pools;
- enforce active state, Tenant scope, SoD, and revocation;
- support bounded candidate search for the UI.

As-Built evidence:
[`docs/slices/w80_ca00t_3_oa_candidate_and_authority_resolution.md`](../../slices/w80_ca00t_3_oa_candidate_and_authority_resolution.md).

### W80-CA00T.4: WC Blocking Routing and Reference Delivery

**Status:** COMPLETE

- route approval and consent gates by frozen execution order;
- reuse direct and atomic role-pool claim behavior;
- deliver references through non-blocking outbox/inbox evidence;
- prove concurrency, ACK loss, lease recovery, replay, and restart.

**Checkpoint Gate:** actual EOS/OA/WC PostgreSQL migration, policy, claim, and
delivery smoke after W80-CA00T.4.

As-Built evidence:
[`docs/slices/w80_ca00t_4_wc_blocking_routing_and_reference_delivery.md`](../../slices/w80_ca00t_4_wc_blocking_routing_and_reference_delivery.md).

### W80-CA00T.5: AE API and Three-Line Review UI

**Status:** COMPLETE

- expose typed preview, candidate, submission, progress, and detail contracts;
- implement separate approval, consent, and reference editors;
- implement role-pool `담당하기`, rejection reason, and reference-only states;
- preserve owner, Tenant, and attachment authorization.

As-Built evidence:
[`docs/slices/w80_ca00t_5_ae_api_and_three_line_review_ui.md`](../../slices/w80_ca00t_5_ae_api_and_three_line_review_ui.md).

### W80-CA00T.6: Project Budget and Catalog Document Reconciliation

**Status:** COMPLETE

- rebind positive initial Project Budget finance authority as consent;
- prove ordinary proposal and leave/HR policy examples without hardcoding;
- preserve one composite Project case and atomic Project/Budget activation.

As-Built evidence:
[`docs/slices/w80_ca00t_6_project_budget_and_catalog_reconciliation.md`](../../slices/w80_ca00t_6_project_budget_and_catalog_reconciliation.md).

### W80-CA00T.7: Protected PostgreSQL and Playwright Acceptance

**Status:** COMPLETE

- exercise employee, PART_LEAD, TEAM_LEAD, and GROUP_LEAD origins;
- exercise zero-to-four approval decisions, zero-to-five consents, and
  zero-to-five references;
- exercise direct and role-pool consent, rejection/resubmission, revocation,
  cross-Tenant denial, restart, replay, and zero-residue behavior;
- capture authenticated editor, inbox, claim, decision, reference, rejection,
  and resubmission screens with numbered evidence.

As-Built evidence:
[`docs/slices/w80_ca00t_7_protected_postgresql_and_playwright_acceptance.md`](../../slices/w80_ca00t_7_protected_postgresql_and_playwright_acceptance.md).

### W80-CA00T.8: Full Gate, As-Built, and CA00S.8B.7 Resume

**Status:** COMPLETE

- run the Repository Full Gate with the admitted two-lane owner-service gate;
- record coverage and migration/index evidence;
- freeze the As-Built line model and compatibility status;
- resume and close the installed Project/Budget parent journey.

As-Built evidence:
[`docs/slices/w80_ca00t_8_full_gate_as_built_and_ca00s8b7_resume.md`](../../slices/w80_ca00t_8_full_gate_as_built_and_ca00s8b7_resume.md).

## 15. Acceptance Matrix

CA00T closes only when the repository proves that:

1. the requester is visible but never an approval decision stage;
2. approval contains at most four decision stages and follows the fresh
   requester-relative organization ladder;
3. consent contains at most five human gates and never uses a fake position;
4. reference contains at most five recipients and never blocks finalization;
5. amount/document policies produce deterministic, explainable line previews;
6. a user cannot remove mandatory gates or lower the required approval ceiling;
7. line revisions and their hashes are immutable after submission;
8. direct and role-pool consent both enforce fresh OA authority and SoD;
9. concurrent pool claims produce exactly one assignee;
10. authority revocation invalidates a pending claim or decision;
11. approval/consent rejection terminalizes the case and resubmission creates a
    new document revision, line revision, and case;
12. reference ACK loss does not block approval or finalization;
13. historical approval-only policies and cases remain readable;
14. positive initial Project Budget approval uses one composite case with
    finance consent and atomic activation;
15. AE Web shows three user-safe lines and no raw JSON or internal command name;
16. replay, restart, cross-Tenant denial, attachment authorization, and
    zero-residue checks pass on actual PostgreSQL; and
17. no product path contains scenario-specific fixtures or authority bypasses.

## 16. Exit and Stop Conditions

The implementation must stop for an explicit decision if source audit shows
that any of the following would be required:

- mutating historical submitted line or decision evidence;
- changing WC work ownership in a way that breaks existing accounting or
  Project approval replay;
- allowing reference recipients to block a case;
- introducing a second authority SoR outside OA/EOS;
- weakening Project initial Budget atomicity; or
- retaining the old schema by encoding finance authority as an organization
  position.

W80-CA00T.8 closed on 2026-12-13. This document is now the frozen As-Built
authority for the three-line model, and the installed Project/Budget parent
journey is closed.
