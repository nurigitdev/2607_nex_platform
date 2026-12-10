# NeX MyBee W80-CA00Q Product-Grade Stateful MyBee Live Journey and Rejection/Re-entry Boundary v1.0

**Status:** CLOSED / PROTECTED PRODUCT JOURNEY AND EXACT-HEAD FULL GATE PASSED

**Predecessors:** W80-CA00P.6, W80-CA00I.7.6

**Boundary:** protected Tenant and company provisioning -> organization and
employee authority -> Project rejection/revision/resubmission/approval ->
business-proposal rejection/revision and two-/three-stage approval -> two
independent spend/evidence/VoucherCandidate correction and Journal posting
journeys -> Project P&L reconciliation -> restart, replay, cross-Tenant, and
zero-residue closure

## 1. Purpose

The current installed Tenant-to-Journal acceptance proves many individual
product boundaries, but it does not yet prove one realistic, restart-safe
business lifecycle. Some prerequisite state is still established by test
harness helpers, the Project rejection path uses a separate application instead
of correcting the rejected request, and the protected matrix runs isolated
approval outcomes rather than a continuous company workflow.

W80-CA00Q promotes the live journey from a large smoke script to a staged
product acceptance system. Each stage uses authenticated product APIs or UI to
change state, records a typed checkpoint receipt, and can resume after process
or host restart without replaying completed business mutations.

The amendment does not add scenario-specific behavior to product code. It
closes missing product contracts first and then composes them through a
manifest-driven journey.

## 2. Source-Backed Entry Findings

| Capability | Current state | W80-CA00Q decision |
| --- | --- | --- |
| OA Tenant and first Tenant Admin | Product capability exists | Reuse and verify effective authority |
| Legal Entity, D12 source admission, COA adoption, numbering, period, FX, and approval boundary | Protected idempotent EOS foundation provisioning exists; the live runner still uses historical seed helpers | Compose the admitted profile through TEST_MYBEE_001 and retire direct business-state seeding |
| Organization hierarchy and leadership | Product API/UI exists | Reuse with the TEST_MYBEE_001 hierarchy |
| Employee subject, membership, Role, Group, and credential state | OA capability exists | Reuse; OA remains authorization SoR |
| Employee phone and email | OA explicitly rejects this private profile data | EOS Employee Directory becomes business-profile SoR |
| Project rejection and correction | Rejection is terminal; revision accepts DRAFT only | Admit rejected-application re-entry through a new revision |
| BusinessProposal rejection and correction | EOS revision accepts DRAFT or REJECTED; Web permits DRAFT only | Promote existing backend behavior to the installed product contract |
| Two-/three-stage business approval | Existing protected matrix proves routes independently | Reuse in one continuous journey |
| Accounting rejection and correction | Existing latest-revision resume path exists | Reuse for both dinner and taxi vouchers |
| Immutable Journal posting | Existing governed WRITE and EOS posting exist | Reuse with exact evidence and approval lineage |
| Project P&L | Product projection APIs exist | Reconcile the two newly posted costs and source lineage |

## 3. Canonical Decisions

### 3.1 A staged journey, not one opaque script

The canonical journey consists of `TEST_MYBEE_001` through
`TEST_MYBEE_008`. All tests share one admitted run identity and one isolated
Tenant while retaining independent stage checkpoints.

Each stage has these states:

```text
NOT_STARTED -> RUNNING -> PASSED
                       -> FAILED_RETRYABLE
                       -> FAILED_TERMINAL
```

- `PASSED` is immutable for the same stage semantic hash.
- retry resumes the first incomplete action from authoritative service state;
- exact replay returns the prior business identities and one checkpoint;
- a changed scenario manifest creates a new run and cannot mutate prior
  evidence;
- completed business rows are never deleted merely to make a rerun pass;
- cleanup removes only run-owned test state after final evidence admission.

The runner may orchestrate API and browser actions, but it is not a business
authority and must not manufacture approval, evidence, Project, Journal, or
P&L outcomes.

### 3.2 Tenant and company provisioning

`VO00` is the canonical TEST_MYBEE_001 Tenant code. It may be used only in
run-isolated `nex_*_test` schemas or an explicitly admitted dedicated demo
environment. Shared development or production data must not be reset to make
this fixed identity available.

Platform Admin starts one protected Tenant-provisioning workflow. Service
ownership remains separated:

- OA owns Tenant identity, first Tenant Admin, subjects, membership, Role,
  Group, effective authorization, credentials, and session invalidation;
- EOS owns the NuRiVoice Legal Entity and company business master;
- EOS owns the reserved default NVT Project, numbering profile, required five
  D12 WorkCodeSets, approved COA adoption, posting/FX/period prerequisites, and
  default approval-policy bindings;
- AE exposes the Platform Admin facade and a bounded provisioning-status
  projection; it does not duplicate OA or EOS state.

Provisioning is idempotent and restart-safe. A Tenant is not reported as
`BUSINESS_READY` until every mandatory OA and EOS receipt is present and
semantically matches the requested profile. Partial failure remains visible and
resumable; it is not hidden by direct database seeding.

### 3.3 Organization and employee ownership

TEST_MYBEE_001 creates this hierarchy through product commands:

```text
NuRiVoice Legal Entity / company root
  Technology Research Institute
    Telecom Service Group
  Manufacturing Group
  Management Administration Team
  Quality Management Team
```

The protected runtime profile provides the localized display labels. Stable
organization codes, subject IDs, employee numbers, and position identities are
used for persistence and authority.

Seven employee profiles cover these business roles:

1. CEO;
2. research group lead;
3. accounting team lead and accounting approver;
4. research team lead;
5. research employee and ordinary requester;
6. telecom team lead;
7. telecom employee.

OA stores only identity, account status, memberships, groups, roles, and
authorization metadata. EOS owns the Tenant-scoped Employee Directory business
profile, including display name, organization assignment, position, bounded
work responsibility, email, and phone. Contact data must not be copied into OA
metadata, JWT claims, progress events, debug logs, screenshots, or ordinary
test reports.

Implementation must first audit whether an existing EOS structure can safely
represent the Employee Directory. If it cannot, a minimal EOS migration and
privacy review is required before TEST_MYBEE_001 implementation. Reusing OA
metadata as a shortcut is prohibited.

### 3.4 Protected identity and secret profile

The repository contains only the versioned profile schema and synthetic
examples. The actual TEST_MYBEE_001 identities, localized names, employee
numbers, contact values, and initial credential are supplied through a
restricted runtime profile referenced by `NEX_MYBEE_LIVE_PROFILE_FILE`.

- the file must be owner-readable only and must not be copied into reports;
- the common initial password is supplied through an independent secret
  reference such as `NEX_MYBEE_LIVE_INITIAL_PASSWORD_FILE` or OpenBao;
- command lines, process listings, structured logs, screenshots, checkpoint
  payloads, and Git history must not contain the password;
- reports record only the admitted profile digest, subject aliases, masked
  contact projections where required, and authorization outcomes;
- password rotation or forced first-login change is a separate product policy
  and is not bypassed by this journey.

### 3.5 Project rejection and re-entry

This amendment supersedes only the terminal-rejection usability rule in
W80-CA00O and W80-CA00P. The rejected committee approval case and all decisions
remain terminal and immutable. The Project application aggregate may re-enter
review through a new revision:

```text
DRAFT(r1) -> SUBMITTED(r1) -> REJECTED(r1)
          -> DRAFT(r2) -> SUBMITTED(r2) -> APPROVED(r2)
```

- request code and application identity remain stable;
- rejection timestamp, reason, approval-case identity, and rejected revision
  remain immutable;
- only the original applicant may create the next DRAFT revision;
- the correction must change the application semantic hash;
- prior approval bindings are historical and cannot authorize the new
  revision;
- resubmission creates a new approval case bound to the new revision hash;
- registration Project Code is allocated only after final approval;
- exact replay cannot allocate another Project or Project Code.

Copy-to-new-application may remain as a user convenience, but it is not the
canonical correction path for TEST_MYBEE_002.

### 3.6 BusinessProposal rejection and re-entry

The same separation applies to a business proposal:

- the rejected BUSINESS_FORMAL case is terminal and immutable;
- EOS appends a new proposal revision and returns the aggregate to DRAFT;
- Web and AE facade expose owner correction only for the latest rejected
  revision;
- the new revision must pass policy preview and explicit submission again;
- a new approval case and approval-line hash are required;
- no approved envelope, SpendExecution, VoucherCandidate, or Journal may be
  derived from the rejected revision.

This promotes the existing EOS DRAFT-or-REJECTED revision capability; it does
not create a second proposal aggregate or queue.

### 3.7 Spend, evidence, voucher correction, and posting

Each expense follows the existing product lineage:

```text
Approved BusinessProposal
  -> ApprovedDocumentEnvelope
  -> SpendExecution
  -> admitted Evidence set
  -> VoucherCandidate revision
  -> accounting approval
  -> governed NSL WRITE
  -> immutable PostedJournal
```

TEST_MYBEE_005 and TEST_MYBEE_006 use different SpendExecution,
VoucherCandidate, approval, and Journal identities. The first accounting
submission includes admitted payment evidence but intentionally lacks the
receipt required by the accounting review policy. Rejection is therefore a
business decision, not a bypass of the `EVIDENCE_READY` creation boundary.

Correction appends the receipt to a new immutable evidence-set hash, creates a
new VoucherCandidate revision, and opens a new accounting approval case. The
old evidence set, rejected Candidate revision, decision reason, and checkpoint
remain immutable. Approval and posting use only the latest admitted revision.

The requester and accounting approver must be different principals. Neither
business nor accounting self-approval is allowed.

### 3.8 Project P&L

TEST_MYBEE_007 refreshes and reads Project P&L through product APIs after both
Journals are POSTED. It proves:

- each dinner and taxi cost is represented exactly once;
- projection rows retain immutable source Journal and Journal-line lineage;
- currency and accounting-period authority match the Project company;
- a second refresh is an exact replay and does not duplicate cost;
- unrelated Tenant, company, Project, payroll-private, and residual-allocation
  data is absent from the requester projection;
- aggregate totals reconcile to the admitted source lines.

No direct projection-table mutation is allowed in the runner.

## 4. Stateful Checkpoint Contract

Every stage receipt includes only bounded, non-secret evidence:

```text
journey_run_id
scenario_manifest_hash
stage_id
stage_semantic_hash
tenant_id
actor_aliases
authoritative_resource_refs
resource_versions
authority_receipt_refs
result_hashes
started_at / completed_at
evidence_manifest_ref
terminal_status
```

The receipt never stores a password, token, raw contact profile, attachment
bytes, raw private object reference, raw prompt, or unrestricted API payload.
Restricted DEBUG evidence remains governed by W80-CA00 and is referenced by
digest rather than copied into the checkpoint.

Checkpoint truth never replaces service truth. At resume, the runner validates
the receipt against current OA/EOS/WC/AE/WA state. A mismatch is reported as a
typed reconciliation failure and fails closed.

## 5. Canonical Scenarios

### 5.1 TEST_MYBEE_001: Tenant and baseline product provisioning

1. Platform Admin creates Tenant `VO00` and the NuRiVoice Legal Entity.
2. The product provisions the first Tenant Admin and validates effective
   Tenant-Admin authority.
3. EOS provisions mandatory Tenant business master and reports
   `BUSINESS_READY` only after exact admission.
4. Tenant Admin creates the canonical organization hierarchy.
5. Tenant Admin creates the seven employee subjects, Employee Directory
   profiles, memberships, positions, Roles, Groups, and approval authority.
6. Each user authenticates with the protected initial credential, and the
   journey verifies role-appropriate menus and denied scopes.
7. The stage verifies organization ancestry, leadership ladder, accounting
   SoD, session authority, and no PII or secret residue.

### 5.2 TEST_MYBEE_002: Project rejection, correction, and approval

1. The requester creates one Project application with independent PM and
   multiple initial members.
2. The requester reviews attachments and explicitly submits revision 1.
3. The active committee stage rejects with a mandatory reason.
4. The requester observes the rejection receipt, corrects the same application
   into revision 2, and explicitly resubmits.
5. The required committee stages approve revision 2 in order.
6. EOS allocates one Project Code and ACTIVE Project; OA entitlement and AE PA
   synchronization reach ready state.
7. The stage proves stable request code, distinct approval cases, immutable
   rejected history, and no duplicate Project.

### 5.3 TEST_MYBEE_003: Proposal rejection, correction, and two-stage approval

1. The requester creates a Project-scoped proposal DRAFT.
2. The requester reviews content, attachment manifest, amount, and the computed
   two-stage route, then submits revision 1.
3. An active approver rejects with a mandatory reason.
4. The requester appends revision 2 and explicitly resubmits.
5. Two distinct approvers approve in sequence.
6. EOS creates exactly one ApprovedDocumentEnvelope for revision 2 and none for
   revision 1.

### 5.4 TEST_MYBEE_004: Independent three-stage business approval

1. The requester creates a separate higher-authority proposal.
2. Policy resolution produces an exact three-stage route from fresh
   organization and amount authority.
3. Three distinct active approvers decide in order; later stages remain
   inactive until predecessor approval.
4. The stage proves self-approval denial, stale-authority denial, replay, and
   one approved envelope.

### 5.5 TEST_MYBEE_005: Dinner expense voucher correction and posting

1. The requester records dinner SpendExecution under an approved envelope.
2. The product admits initial payment evidence and creates one VoucherCandidate
   revision.
3. The requester reviews and submits the voucher for accounting approval.
4. The accounting approver rejects because the required receipt is absent or
   insufficient and records a mandatory reason.
5. The requester adds the receipt, appends the latest Candidate revision, and
   resubmits.
6. A distinct accounting approver approves; NSL WRITE posts exactly one
   immutable Journal.

### 5.6 TEST_MYBEE_006: Night taxi voucher correction and posting

TEST_MYBEE_006 repeats the same product contract with a different expense,
evidence set, Candidate, approval case, idempotency identity, and Journal. It
must not reuse dinner-specific values or rely on ordering side effects from
TEST_MYBEE_005.

### 5.7 TEST_MYBEE_007: Project P&L reconciliation

The journey refreshes the approved Project P&L and reconciles the two posted
expense lines to their source Journals. Query replay, watermark rebuild,
authorization, privacy, and stable totals are verified.

### 5.8 TEST_MYBEE_008: Operational closure

1. Restart OA, AE, WC, EOS, WA, and the admitted workers at defined stage
   boundaries.
2. Reconcile checkpoints and continue without duplicate business mutation.
3. Replay create, submit, decision, evidence, resume, WRITE, publication, and
   P&L refresh commands.
4. Prove cross-Tenant, wrong-owner, wrong-stage, inactive-user, stale-version,
   and SoD denial.
5. Verify no pending RuntimeJob, WC delivery, EOS outbox, unacknowledged result,
   or temporary private object remains.
6. Record authenticated Playwright screenshots at every visible state change,
   restricted DEBUG evidence, database lineage receipts, and exact image/source
   revisions.

## 6. Product and Test Separation

Product code must remain independent of `TEST_MYBEE_*`, `VO00`, NuRiVoice,
employee aliases, organization labels, fixed amounts, Project counts, approval
outcomes, receipt filenames, and the dinner/taxi scenario.

The committed runner may know stage identifiers and the profile schema. All
business values come from the admitted runtime manifest. Product behavior is
selected through ordinary catalog, policy, authority, and capability records.

Direct database writes are allowed only for database lifecycle operations such
as migration and run-isolated schema creation. Business setup and transitions
must use protected product APIs or authenticated UI. SQL may be used for
read-only evidence and residue assertions.

Existing `_seed_eos`, `_seed_business_master`, synthetic Project outcomes, and
similar helpers may remain for bounded unit or legacy regression tests, but
they are not admissible evidence for W80-CA00Q.

## 7. Evidence and Acceptance

Each stage must provide:

- a machine-readable receipt and evidence manifest;
- screenshots following semantic DOM assertions for every visible transition;
- authoritative API receipts and read-only PostgreSQL lineage assertions;
- restricted DEBUG logs with secrets, tokens, contact PII, and attachment bytes
  redacted;
- exact source revision, OCI image manifest, migration inventory, provider
  revision when used, and profile digest;
- replay, restart, authority-denial, and residue results.

Remote generation is required only for stages that exercise IA natural-
language activation. Administrative and deterministic correction paths must
also be testable without a provider. A provider result never substitutes for
OA, EOS, WC, or accounting authority.

The final Repository Full Gate uses the admitted W80-CA00I.7 execution profile.
Cross-service PostgreSQL, Compose, browser, provider, restart, and zero-residue
acceptance remains serial protected work.

## 8. Slice Plan

### W80-CA00Q.0: Source Reconciliation and Secure Journey Manifest

- freeze product-operation inventory and gap ownership;
- add the non-secret manifest schema, secret/profile admission, stage receipt,
  and resume contract;
- prohibit direct business-state seeding and scenario residue in product code.

**As-Built:** CLOSED on 2026-12-07. The admitted runner validates a protected
VO00 profile and separately protected initial-password file, creates only an
empty ordered checkpoint store, and performs no business mutation. Stage
receipts are atomic, replay-safe, bounded, and reject secrets, contact PII,
raw prompts, tokens, and private object references. Existing M10 seed helpers
remain historical test-harness evidence and are explicitly inadmissible for
CA00Q acceptance.

### W80-CA00Q.1: TEST_MYBEE_001 Product Provisioning

- close Tenant-to-business-ready provisioning;
- close EOS Employee Directory ownership and privacy;
- provision and verify organization, users, authority, and credentials through
  product paths.

**As-Built:** CLOSED on 2026-12-08. `W80-CA00Q.1A`, `W80-CA00Q.1B`, and
`W80-CA00Q.1C` close Employee Directory ownership, Tenant Business Foundation,
and bootstrap-bound initial credential activation respectively. The parent
Slice now composes them through installed product paths: Platform Admin creates
the Tenant and first administrator; Tenant Admin creates the admitted business
foundation, organization hierarchy, users, leadership, authority, credentials,
and Employee Directory profiles. The exact-head acceptance passed against all
8 actual test PostgreSQL databases and 229 current migrations with canonical
Compose, OpenBao, RustFS, Playwright, signed workers, restart, exact replay,
cross-role SoD, and zero residue. Eight actors authenticated before and after
restart; 8 screenshots were retained. No remote provider was required or
contacted. Historical M10 direct business-state seeds are not evidence for this
closure. Source and evidence details are fixed in
`docs/slices/mybee_phase1_w80_ca00q1_product_provisioning.md`.

### W80-CA00Q.2: TEST_MYBEE_002 Project Rejection/Re-entry

- admit REJECTED-to-new-DRAFT revision semantics;
- update AE facade/Web and committee projection;
- verify one request code, two immutable cases, and one ACTIVE Project.

**Storage prerequisite As-Built:** `W80-CA00Q.2A` CLOSED on 2026-12-08.
Migration `2563` makes Project approval cases revision-scoped, binds every
decision to its complete case lineage, preserves rejected cases as immutable
terminal evidence, and permits only a changed new DRAFT revision under the same
request identity. Revision 1 keeps its historical identity and WC binding;
later revisions use deterministic case identities. Fresh and `2562 -> 2563`
actual PostgreSQL paths passed with zero schema residue. The installed UI and
continuous rejection/re-entry journey remain owned by the parent `.2` Slice.
Detailed evidence is fixed in
`docs/slices/mybee_phase1_w80_ca00q2a_revision_scoped_project_approval_case_persistence.md`.

**Authority corrective As-Built:** `W80-CA00Q.2B` CLOSED on 2026-12-08. EOS
resolves every committee stage from the Project Manager's active organization
ancestry, persists an immutable concrete-approver binding, and publishes the
exact principal and organization scope to WC. OA position roles are not
duplicated; OA continues to validate active identity and fresh
`approval:decide` authority. The exact-head installed journey passed with one
stable request code, revision 2 rejected, corrected revision 3 approved by
`TEAM_LEAD -> GROUP_LEAD -> CEO`, one ACTIVE Project, synchronized OA/PA state,
restart/exact replay, 16 screenshots, and zero isolated-schema residue. The
organization authority effective date is independent of Project schedule data.
Detailed authority evidence is fixed in
`docs/slices/mybee_phase1_w80_ca00q2b_project_committee_approver_authority.md`.
The parent journey evidence is fixed in
`docs/slices/mybee_phase1_w80_ca00q2_project_rejection_reentry.md`.

### W80-CA00Q.3: TEST_MYBEE_003 Proposal Rejection/Re-entry

- expose existing rejected-proposal revision behavior in installed product;
- bind new policy preview and approval case;
- verify two-stage success after rejected revision.

**As-Built:** CLOSED on 2026-12-08. The installed journey preserved revision 2
and its rejected approval case as immutable evidence, appended corrected DRAFT
revision 3, created a distinct revision-scoped case, and approved it through
ordered `TEAM_LEAD -> GROUP_LEAD` stages. EOS organization ancestry supplies
leadership positions while OA remains the fresh identity and scope authority;
organization positions are not copied into OA roles. Terminal approval
receipts resume a registered Product wait but remain valid manual/menu flow
receipts when no Product wait exists. The exact-head acceptance passed against
all eight actual test PostgreSQL databases and 231 current migrations with
canonical Compose, OpenBao, RustFS, Playwright, signed workers, restart, exact
replay, 28 retained screenshots, and zero residue. AE statement coverage rose
to `96.39846%` and branch coverage remained `94.41686%`; EOS rose to
`96.78922%` statement and `94.88978%` branch. Detailed evidence is fixed in
`docs/slices/mybee_phase1_w80_ca00q3_proposal_rejection_reentry.md`.

### W80-CA00Q.4: TEST_MYBEE_004 Three-Stage Approval

- execute the independent three-stage policy and negative authority matrix;
- preserve ordered activation, SoD, and immutable decision evidence.

**As-Built:** CLOSED on 2026-12-08. The installed product journey registered a
separate organization-backed three-stage policy and approved a reviewed
BusinessProposal through ordered `TEAM_LEAD -> GROUP_LEAD -> CEO` gates owned
by three distinct active principals. The requester, an active non-nominated
approver, and inactive later stages could not inspect or decide an unauthorized
gate. All three decisions replayed exactly, one revision-scoped case produced
one ACTIVE approved-document envelope, and restart preserved the same terminal
state. The exact-head acceptance passed against all eight actual test
PostgreSQL databases and 231 current migrations with canonical Compose,
OpenBao, RustFS, Playwright, signed workers, 36 retained screenshots, and zero
residue. No remote provider, product migration, or scenario-specific runtime
branch was required. Detailed evidence is fixed in
`docs/slices/mybee_phase1_w80_ca00q4_three_stage_approval.md`.

### W80-CA00Q.5: TEST_MYBEE_005 Dinner Voucher Journey

- execute spend, evidence, accounting rejection, receipt correction, approval,
  NSL WRITE, and immutable posting through product paths.

**Corrective As-Built:** `W80-CA00Q.5A` CLOSED on 2026-12-08. EOS now admits
correction evidence only in `RETURNED_FOR_CORRECTION`, appends the evidence and
new VoucherCandidate revision atomically, and binds every new revision to an
immutable evidence-set hash and identity/hash snapshot. Historical revisions,
rejection evidence, and the legacy header binding remain immutable; malformed,
cross-owner, non-latest, or drifted evidence fails closed. Migration `2565`
extends the existing revision table without adding a table or queue. The EOS
Slice Gate passed with `2897 passed`, statement `96.80%`, and branch `94.91%`.
The parent installed journey may resume; it is not closed by this corrective
slice. Detailed evidence is fixed in
`docs/slices/mybee_phase1_w80_ca00q5a_accounting_rejection_evidence_amendment.md`.

**Corrective As-Built:** `W80-CA00Q.5B` CLOSED on 2026-12-09. Product accounting
approval routing through a fresh OA `finance_approver` authority set. One
eligible principal is targeted directly; multiple principals receive one WC
role pool with an append-only first-claim-wins human assignment. Project
identity remains accounting lineage rather than an approver-membership gate,
and fresh role, SoD, revocation, replay, and restart checks are enforced at the
claim and decision boundaries. Existing organization approvals and their
semantic hashes remain compatible. The parent Q5 installed journey proved one
immutable rejected case, one approved case, latest-revision posting, and exact
restart replay. Detailed evidence is recorded in
`docs/slices/mybee_phase1_w80_ca00q5b_accounting_approval_claim.md`.

**Corrective As-Built:** `W80-CA00Q.5C` CLOSED on 2026-12-09. It preserves the existing
fail-closed WC WorkResult and IA publication semantics and corrects the actual
upstream cause of the post-Posting failure. The stateful Project journey now
uses the same product-neutral signed D12 WorkCodeSet activation and exact
business-readiness replay boundary as the earlier installed acceptance before
Q3-Q5 extensions begin. No failed result is promoted to success, and no
scenario value, table, or queue is added. The exact-head acceptance used the
canonical nine-image release set, actual PostgreSQL, signed trust, Playwright,
and `Qwen3.8-Flash-Next`; it produced one `SUCCEEDED` AgentResult, published one
IA terminal result, posted one immutable Journal, preserved all state through
restart/exact replay, retained 13 ordered Q5 captures, and returned
`zero_residue=true`. The selected PM capability remains separate from the
Project `MANAGER` entitlement and was admitted through the existing Tenant
Administration Role/Group APIs. Detailed evidence is recorded in
`docs/slices/mybee_phase1_w80_ca00q5c_pa_work_result_ia_publication.md`.

**Parent As-Built:** `W80-CA00Q.5` CLOSED on 2026-12-09. The continuous product
journey completed two-stage business approval, spend and evidence review,
accounting rejection, evidence-bound correction revision, accounting approval,
NSL WRITE, immutable Journal Posting, PA result finalization, and IA owner
publication. Actual database checks, restart/replay checks, and cleanup all
passed without direct business-state writes or scenario-specific runtime
branches.

### W80-CA00Q.6: TEST_MYBEE_006 Taxi Voucher Journey

- prove a second independent corrected voucher and Journal without fixture,
  replay-key, evidence, or lineage collision.

**As-Built:** `W80-CA00Q.6` CLOSED on 2026-12-09. The exact-head installed
journey completed `TEST_MYBEE_005` before admitting `TEST_MYBEE_006`, then ran
the night-taxi expense through the same generic product path: two-stage
business approval, explicit SpendExecution and evidence review,
VoucherCandidate submission, accounting rejection, immutable evidence-bound
revision, accounting approval, governed NSL WRITE, immutable Journal Posting,
and IA result publication. Q5 and Q6 each produced one SpendExecution, one
Candidate with three immutable revisions, two evidence rows, one rejected and
one approved accounting case, one PostedJournal, and one `SUCCEEDED` IA
result. All cross-scenario business, replay, evidence, approval, interaction,
and Journal identities were distinct. Actual PostgreSQL, canonical Compose,
signed trust, OpenBao, RustFS, Playwright, and `Qwen3.8-Flash-Next` generation
passed; both checkpoints replayed exactly, identities remained stable after
restart, `62` ordered screen captures were retained, and cleanup returned
`zero_residue=true`. No migration, table, queue, direct business-state write,
fixture-specific runtime branch, or scenario fallback was added. Detailed
evidence is recorded in
`docs/slices/mybee_phase1_w80_ca00q6_taxi_voucher.md` and
`reports/deployment/mybee-w80-ca00q6-taxi-voucher.json`.

### W80-CA00Q.7: TEST_MYBEE_007 P&L Reconciliation

- refresh and reconcile Project P&L from the two posted source lines;
- prove replay, rebuild, authorization, privacy, and query performance.

**As-Built:** `W80-CA00Q.7` and corrective product activation Slice
`W80-CA00Q.7A` CLOSED on 2026-12-09. The canonical
`FINANCE.PROJECT_PNL.RECONCILE` READ operation resolves Project Code and
accounting period inside EOS, admits the two immutable posted expense Journals
as deterministic direct SourcePools, rebuilds the existing Project P&L
projection, and returns an owner-safe typed result through the signed D04 Skill
and installed product runtime. Fresh `finance:report:read` authority,
cross-Tenant denial, payroll-detail privacy, replay, restart, and rebuild
boundaries passed. The protected natural-language IA journey used admitted
Qwen3.8-Flash-Next INTENT/CONTEXT/PLAN stages and displayed Project
`VO00D260001`, 2026 period 12, direct cost `165000.0000`, and operating result
`-165000.0000` in both initial and post-restart Playwright screens. Actual
PostgreSQL, canonical Compose, signed trust, OpenBao, RustFS, exact checkpoint
replay, and zero-residue cleanup passed. No migration, new table, queue,
scenario-specific fallback, or browser-side P&L calculation was introduced.
Detailed evidence is recorded in
`docs/slices/mybee_phase1_w80_ca00q7a_project_pnl_product_operation.md` and
`reports/deployment/mybee-w80-ca00q7a-project-pnl.json`.

### W80-CA00Q.8: TEST_MYBEE_008 Protected Operational Closure

- execute restart/replay/cross-Tenant/zero-residue and screenshot acceptance;
- run the exact-head Repository Full Gate;
- publish the final As-Built evidence and W80 entry decision.

**As-Built:** `W80-CA00Q.8` and the parent `W80-CA00Q` boundary CLOSED on
2026-12-10 against tested source revision
`86086a040e9eb8dc6cc2e4a7b1d2f3d9ef060871`. Protected installed run
`w80ca00q8-20261210-04` passed all eight ordered checkpoints using canonical
Compose, OpenBao, RustFS, Playwright, eight actual test PostgreSQL databases,
signed trust, restart, exact replay, cross-Tenant denial, and admitted
`Qwen3.8-Flash-Next` generation. Cleanup returned `zero_residue=true`.

The retained evidence set contains 66 non-empty, capture-time-ordered PNGs
with contiguous `001_` through `066_` prefixes. The operational evidence hash
is `sha256:bf42fabc5d24c6b6d678073c7172f65c8cfaf508992beeed5c492de9b101a969`;
the screen-manifest hash is
`sha256:a683ecefaf2466bd3dc28c47d0ef072ea83ac993a4b275bc4b3c95645bcaad03`.

Exact-head Full Gate run `w80-ca00q8-exact-head-20261210-r8` passed the
canonical `ca00i7` two-lane profile in `3211.809` seconds for the parallel
full-test phase. Repository statement coverage was `96.02070%` and branch
coverage was `94.55528%`, both above their unchanged thresholds. Detailed
closure evidence is fixed in
`docs/slices/mybee_phase1_w80_ca00q8_protected_operational_closure.md` and the
three `reports/deployment/mybee-w80-ca00q8-*` manifests.

## 9. Prohibited Shortcuts

The implementation must not:

- persist the supplied common password, contact data, or access token in Git,
  reports, screenshots, logs, command lines, or checkpoint payloads;
- place employee contact PII in OA metadata or session claims;
- treat direct SQL seed output as product provisioning evidence;
- create a new Project or proposal merely because an old approval case was
  rejected;
- mutate or reopen a terminal approval case;
- authorize a new revision with an old case, preview, evidence, or content
  hash;
- bypass SpendExecution or `EVIDENCE_READY` to create a VoucherCandidate;
- replace missing receipt correction with an in-place evidence or Candidate
  mutation;
- reuse a Journal, idempotency key, or approval identity across the two expense
  scenarios;
- calculate P&L in the browser or smoke runner;
- add Tenant-, employee-, Project-, outcome-, or scenario-specific branches to
  product runtime code;
- lower coverage, contract, privacy, authority, or Full Gate thresholds.

## 10. Closure Criteria

W80-CA00Q closes only when:

1. all nine Slices are implemented and individually recorded;
2. TEST_MYBEE_001 through TEST_MYBEE_008 pass on one admitted isolated run;
3. product paths replace direct business-state seeding for claimed evidence;
4. Project and proposal correction preserve immutable rejected history and use
   new revision/case authority;
5. both expense Journals and the Project P&L reconcile exactly once;
6. secrets and employee contact PII produce zero report/log/screenshot residue;
7. restart, replay, cross-Tenant, owner, SoD, stale-version, and ACK-loss checks
   pass;
8. all protected screenshots and restricted evidence are hash-bound and
   retained under the admitted policy; and
9. the exact-head Repository Full Gate passes without threshold reduction.

All nine Slices and `TEST_MYBEE_001..008` now satisfy these criteria. The
product-grade stateful journey is complete, its protected evidence is bound to
the tested source revision, and the W80 entry decision is `ADMITTED`.
