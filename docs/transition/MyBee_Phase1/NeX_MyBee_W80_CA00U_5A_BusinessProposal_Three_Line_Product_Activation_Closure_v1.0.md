# NeX MyBee W80-CA00U.5A BusinessProposal Three-Line Product Activation Closure v1.0

**Status:** CLOSED / PARENT W80-CA00U.5 RESUME ADMITTED

**Parent:** W80-CA00U.5 Business Proposal Three-Line Installed Journey

**Predecessors:** W80-CA00G, W80-CA00T, W80-CA00U.4A, W80-CA00U.4

**Boundary:** BusinessProposal approval preview -> participant selection ->
immutable approval-line revision -> submission -> blocking approval/consent ->
non-blocking reference delivery -> replay/restart compatibility

**Database migration:** Not expected. Reuse `eos_approval_line_revision`,
`eos_approval_line_entry`, the existing scoped approval case/stage stores, and
the existing WC approval/reference delivery structures.

## 1. Purpose

W80-CA00T completed a generic three-line foundation for organizational
`APPROVAL`, functional `CONSENT`, and non-blocking `REFERENCE`. Project
application already consumes that foundation, but ordinary BusinessProposal
still projects only organizational approvers and rejects consent stages. Its
preview returns empty consent/reference lines, its selection persists only a
legacy approver list, and its lifecycle cannot route reference participation.

W80-CA00U.5 requires two-stage and three-stage BusinessProposal journeys that
exercise real consent and reference participation. This amendment activates the
completed generic foundation for BusinessProposal without introducing a second
approval engine, queue, or document-specific line table.

## 2. Authority and Precedence

- W80-CA00T remains authoritative for line types, maximum counts, OA authority,
  immutable line revision, WC routing, rejection, resubmission, and replay.
- W80-CA00G remains authoritative for BusinessProposal draft/revision/review and
  explicit user submission.
- W80-CA00U remains authoritative for product-only mutation, fixture policy,
  protected PostgreSQL/Playwright evidence, restart/replay, and zero residue.
- This amendment narrowly supersedes the W80-CA00T.6 compatibility decision
  that kept ordinary BusinessProposal approval-only. Historical approval-only
  receipts remain valid and replayable.
- EOS remains the approval-line and BusinessProposal authority. OA remains the
  principal/Role/Group authority. WC remains the work routing, claim, and
  reference delivery authority. AE remains the protected facade and Web owner.

## 3. Source-Backed Gap

| Concern | Existing product behavior | Required closure |
| --- | --- | --- |
| Policy stages | BusinessProposal accepts only organizational approval stages | admit approval and consent stages from the active policy |
| Preview | consent/reference arrays are always empty | project fresh candidates and selected reference recipients |
| Selection | stores legacy approvers only | resolve and freeze the complete three-line revision |
| Consent | unavailable | support direct principal and atomic authority-role pool |
| Reference | unavailable | deliver through the existing non-blocking WC reference path |
| Replay | compares approval subjects only | bind the immutable line revision/hash while retaining legacy replay |
| Persistence | proposal JSON is the practical line source | generic line revision becomes authoritative; proposal JSON remains compatibility projection |

## 4. Canonical Product Contract

### 4.1 Preview

`BUSINESS.PROPOSAL.PREVIEW_APPROVAL` resolves:

1. the current proposal revision and normalized amount;
2. the active amount/risk/project policy;
3. requester-relative organizational approval stages;
4. OA-backed approval and consent candidate sets; and
5. the selected reference recipients' fresh effective authorization.

The preview returns ordered `approval`, `consent`, and `reference` projections,
their limits, the policy revision/hash, requester authority evidence, candidate
evidence hash, and a semantic preview hash. Preview is read-only and does not
reserve a principal or mutate approval state.

### 4.2 Selection and Immutable Freeze

`BUSINESS.PROPOSAL.SELECT_APPROVAL_LINE` accepts:

- one selected principal for each organizational approval stage;
- an optional direct-principal specialization for each consent stage;
- no direct principal for role-pool consent;
- up to five reference principals; and
- a required reason for every manual replacement of an automatically resolved
  blocking principal.

Selection resolves all principals against fresh OA evidence and freezes one
deterministic line revision per `(tenant_id, proposal_id, proposal_revision)`.
The canonical identity is derived from those values, not from a scenario name.
The immutable line contains contiguous blocking execution order, line-local
order, routing mode, authority evidence, policy revision/hash, requester
authority hash, and reference entries.

The existing proposal `approval_line` JSON remains an approval-compatible
projection for historical readers. It is not the three-line source of truth.
The authoritative hash is the frozen generic line revision semantic hash.

### 4.3 Submission and Routing

Submission must re-resolve the preview, re-admit the requested selection, and
obtain the same frozen line revision/hash. It then:

1. persists the BusinessProposal submission using the compatibility approval
   projection and authoritative line hash;
2. creates or replays the scoped approval case using all blocking policy stages;
3. nominates direct organizational approvers while leaving authority-role
   consent as an atomic WC role-pool claim;
4. routes references through `EosApprovalLineWcRouter.route_references()`; and
5. returns the frozen line revision and WC delivery receipts.

Reference delivery is non-blocking for business approval completion. A
reference recipient receives no decision authority.

## 5. Compatibility and Replay

- Existing approval-only policies produce the same user-visible route and keep
  their legacy `approvers` response.
- Existing submitted approval-only proposals replay from their persisted
  approval projection even if no generic line revision exists.
- New submissions always freeze a generic line revision, including an
  approval-only line.
- Repeating select or submit with identical semantics returns the same line
  revision and delivery identities.
- Changed policy, proposal revision, selected principal, reference set,
  authority revision, or routing mode conflicts fail closed.
- A rejected proposal revision and its line revision remain immutable. A
  corrected proposal revision receives a new deterministic line revision.
- Restart and ACK loss do not create duplicate approval cases, blocking work
  items, reference work items, or document revisions.

## 6. Productization Rules

1. Reuse `EosApprovalLineAuthorityService`,
   `SqlAlchemyEosApprovalLineRevisionRepository`, `EosScopedApprovalService`,
   and `EosApprovalLineWcRouter`.
2. Do not create a BusinessProposal-specific line table, queue, worker, or
   event store.
3. Do not hardcode Tenant, Project count, participant identity, amount band,
   approval depth, consent role, or reference recipient in product code.
4. Product state mutation occurs only through protected public EOS/AE APIs.
5. Test fixtures may supply input principals and policy data but may not choose
   product behavior after admission.
6. DB access in installed acceptance is read-only evidence collection except
   through service-owned migration and product APIs.
7. The UI must use typed projections; raw policy or WC JSON is not user-facing.

## 7. Implementation Sequence

1. Extend the BusinessProposal preview/selection contract with generic
   authority resolution while retaining legacy response fields.
2. Freeze and expose the deterministic generic line revision using the
   existing EOS repository.
3. Extend lifecycle submission/replay to consume the frozen blocking line and
   publish references through existing WC routing.
4. Extend EOS API, AE facade, and Web review controls for direct/role-pool
   consent and reference selection.
5. Add focused unit/contract tests for approval-only compatibility, direct
   consent, role-pool consent, references, stale authority, replay, and
   conflicting selection.
6. Run actual EOS/OA/WC/AE PostgreSQL protected smoke and authenticated
   Playwright acceptance.
7. Close this amendment, then resume W80-CA00U.5.

## 8. Acceptance

The amendment is CLOSED only when all of the following pass:

- approval-only preview/select/submit and replay remain compatible;
- two-stage BusinessProposal freezes approval + role-pool consent + reference;
- three-stage BusinessProposal freezes approval + direct consent + reference;
- WC exposes only the current blocking decision stage and delivers each
  reference once;
- references cannot approve, reject, or block the case;
- rejection, corrected revision, resubmission, restart, replay, and ACK loss
  preserve immutable lineage without duplicates;
- stale or cross-Tenant authority and changed selections fail closed;
- no new queue/table and no scenario-specific product values are introduced;
- actual PostgreSQL and authenticated Playwright evidence pass; and
- the parent W80-CA00U.5 installed journey is ready to resume.

## 9. As-Built Closure

Closed on 2026-12-14 without adding a migration, queue, table, worker, or
scenario-specific product branch. BusinessProposal now consumes the existing
generic approval-line authority and revision repositories, scoped approval
runtime, and WC decision/reference routing. Approval-only proposals retain the
legacy projection and replay path, while new proposal revisions freeze the
authoritative generic line revision.

The protected installed journey proved both proposal variants through public
product paths:

- TEST_MYBEE_003: rejection, append-only corrected revision, two organization
  approvals, atomic `finance_approver` consent claim, non-blocking reference,
  final approved envelope, restart, and replay;
- TEST_MYBEE_004: three ordered organization approvals, atomic consent claim,
  reference delivery, final approved envelope, restart, and replay;
- proposal submit replay uses the immutable persisted `submitted_at` instant
  for reference routing rather than mutable update time or wall-clock time;
- the Playwright consumer claims an authority-role-pool consent before waiting
  for its decision panel; and
- all eight isolated test PostgreSQL schemas were removed after the run.

Verification evidence:

- focused backend/API/runner regression: `33 passed`;
- final Q3/Q4 runner regression: `7 passed`;
- EOS Slice Gate: `3,258 passed`, `88 skipped`, commands `5/5`;
- EOS statement coverage: `96.62692547705849%`;
- EOS branch coverage: `94.38908659549229%`;
- canonical OCI release set: 9 images, 9 manifests, 9 non-root images, 12
  background process checks;
- actual PostgreSQL + authenticated Playwright + restart acceptance: PASS;
- retained screenshots: 39;
- zero isolated-schema and Compose residue: PASS.

Evidence paths:

- `reports/deployment/mybee-w80-ca00q4-three-stage-approval.json`
- `reports/deployment/mybee-w80-ca00q4-browser-evidence.json`
- `reports/mybee/w80-ca00q4-three-stage-approval/`
- `reports/quality/w80-ca00u5a-eos-slice-gate.json`
- `reports/deployment/canonical-platform-oci-image-build.json`
- `reports/deployment/canonical-platform-ae-runtime-image.json`

The admitted product source revision is
`e07ed07cd068f5f200ca1b1b94fea99286e9d126`; the installed release-set digest
is `sha256:40147a9638de3be4f39a587aff5af8447a079ed4378ee8c59e7ae03a0cc403b4`.
The parent W80-CA00U.5 acceptance may now resume; this amendment does not close
the parent by implication.

