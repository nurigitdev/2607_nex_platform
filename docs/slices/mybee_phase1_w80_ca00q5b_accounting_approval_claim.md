# W80-CA00Q.5B Accounting Approval Direct/Role-Pool Claim

## Objective

Route accounting approval to active OA `finance_approver` authorities without
requiring Project membership. A single eligible authority is targeted
directly; multiple eligible authorities share one role pool whose first
successful atomic claim owns the decision.

## Product Contract

- EOS approval policy stages retain `ORGANIZATION_LADDER` as the backward-
  compatible default. Accounting policies opt into `AUTHORITY_ROLE` with
  `authority_role=finance_approver`.
- EOS resolves the active OA candidate set at VoucherCandidate submission.
  Zero eligible candidates fails closed, one produces `DIRECT_PRINCIPAL`, and
  more than one produces `AUTHORITY_ROLE_POOL`.
- The VoucherCandidate requester is excluded before routing. Project Code and
  Project UUID remain immutable accounting lineage, but Project membership is
  not an accounting approval eligibility condition.
- WC stores one append-only `wc_approval_claim` for each role-pool approval
  work item. There is no release, transfer, defer, or lease operation. A stuck
  assignment is resolved by rejecting/cancelling and resubmitting a new
  revision-scoped approval case.
- The same claimant may replay a claim. A competing claimant receives `409`.
  Only the claimant may approve or reject.
- Both direct and pool decisions revalidate fresh OA `approval:decide`, the
  required authority role, tenant identity, requester SoD, and active status.
  Revocation after claim denies the terminal decision.
- Existing organizational, NSL WRITE, and Agent formal approval behavior stays
  on the legacy target contract. Their semantic policy hashes remain stable.
- AE exposes the WC claim facade without accepting browser-supplied tenant or
  subject identity. AE Web shows `담당하기` only for an unclaimed role pool and
  enables decision controls only after the current principal owns the claim.
- No Tenant, Project, employee, amount, account, TEST_MYBEE, or scenario value
  is embedded in product runtime code.

## Persistence

- EOS migration `2566_eos_approval_authority_role_routing` adds policy-stage
  routing metadata and widens the scoped-case role reference.
- WC migration `1008_wc_accounting_approval_role_pool_claim` adds routing and
  requester lineage to `wc_approval_work_item` and creates the dedicated
  append-only `wc_approval_claim` table.
- Existing `wc_claim` remains the Agent assignment/lease aggregate and is not
  reused for human accounting ownership.

## Verification

- legacy WC approval regression: `147 passed`, `2 skipped`
- focused EOS/WC/Q5 tests: `43 passed`
- AE approval facade regression: `50 passed`
- AE Web approval React tests: `23 passed`
- actual `nex_wc_test` PostgreSQL concurrent claim/restart smoke: `4 passed`
- actual migrations applied to `nex_wc_test` and `nex_eos_test`: PASS
- WC Slice Gate: `777 passed`, `28 skipped`; statement `97.27%`, branch
  `94.08%`
- EOS Slice Gate: `2905 passed`, `80 skipped`; statement `96.76%`, branch
  `94.81%`
- AE API Slice Gate: `7505 passed`, `57 skipped`; statement `96.38%`,
  branch `94.39%`
- AE Web Slice Gate: `297 passed`; statement `97.78%`, branch `97.28%`
- first protected parent Q5 installed attempt: fail-closed before business
  mutation because the previously admitted WC image predates migration `1008`;
  cleanup reported `zero_residue=true`
- exact-head image replay reached the existing Project approval flow and found
  that AE's fail-closed WC response admission had not yet admitted the new
  `assignment` projection. WC retained the direct-target PENDING item and the
  runner again cleaned up with `zero_residue=true`.
- corrective AE projection admission: legacy responses remain compatible;
  present assignment metadata is exact-field and semantic validated for
  `LEGACY_TARGETS`, `DIRECT_PRINCIPAL`, and `AUTHORITY_ROLE_POOL`.
- corrective focused regression: `58 passed`; all new assignment-validator
  lines and branches covered
- corrective AE API Slice Gate: `7513 passed`, `57 skipped`; statement
  `96.38%`, branch `94.40%`; contracts and ownership audits PASS
- second exact-head replay completed the Project rejection/revision/three-stage
  approval flow, then exposed a purpose-classification drift: named business
  document approvers were incorrectly emitted as accounting
  `DIRECT_PRINCIPAL` routes without an accounting authority role. Cleanup again
  reported `zero_residue=true`.
- purpose-scoped routing correction: only `ACCOUNTING_POSTING` selects
  `DIRECT_PRINCIPAL` or `AUTHORITY_ROLE_POOL`; named `DOCUMENT_SIGNOFF` and
  existing committee targets remain `LEGACY_TARGETS`.
- corrective EOS/WC focused regression: `43 passed`, `2 skipped`
- corrective EOS Slice Gate: `2902 passed`, `80 skipped`; statement `96.76%`,
  branch `94.81%`; contracts and product dependency audits PASS
- third exact-head replay failed before remote generation because the live
  runner process did not receive `NEX_MO_VLLM_API_KEY`. The authenticated
  provider preflight returned `Qwen3.8-Flash-Next` immediately; no product
  mutation occurred and the isolated runtime was removed.
- authenticated replay completed four live generation calls and reached the
  installed PA handoff. DEBUG evidence then exposed a separate authority-time
  defect: `DOCUMENT_SIGNOFF` policy selection reused the historical expense
  recognition date even though the proposal was being submitted under the
  current approval authority.
- transaction preparation now resolves business and accounting approval
  policies at one fresh, aware authority clock instant. LegalEntity, Project
  binding, COA account, and AccountingPeriod resolution remain bounded to the
  transaction recognition date.
- authority-time focused regression: `38 passed`; Q5/authority-client
  regression: `30 passed`
- post-correction EOS Slice Gate: `2902 passed`, `80 skipped`; statement
  `96.76%`, branch `94.81%`; contracts, transition audit, and product
  dependency audit PASS
- exact-head replay passed `TEST_MYBEE_001` through `TEST_MYBEE_004` and
  reached the accounting correction cycle in `TEST_MYBEE_005`. The installed
  projection correctly exposed both the original and revision-scoped
  correction evidence, but the shared browser harness incorrectly required
  the first rendered file name to match `receipt-*.pdf`.
- the protected evidence acceptance is now filename- and ordering-neutral: at
  least one attachment must exist and every rendered attachment must expose
  authenticated open and download resources. Harness regression: Node
  `10 passed`; Q5 Python contract regression: `8 passed`.
- the next exact-head replay passed `TEST_MYBEE_001` through
  `TEST_MYBEE_004`, completed the revision-scoped evidence correction and
  accounting approval path in `TEST_MYBEE_005`, and then failed closed at
  Posting admission with `EOS_ACCOUNTING_OA_SCOPE_DENIED`. DEBUG evidence
  identified that final-stage OA revalidation still selected the legacy
  `position_type` even though the admitted policy used
  `AUTHORITY_ROLE/finance_approver`. Cleanup reported `zero_residue=true`.
- routing-aware stage-role resolution now uses `authority_role` only for an
  `AUTHORITY_ROLE` stage and retains `position_type` for legacy stages. The
  same resolver governs next-stage publication and final Posting OA
  revalidation, preventing contract drift between approval and settlement.
- authority-role focused regression: `113 passed`, `1 skipped`
- latest EOS Slice Gate: `2905 passed`, `80 skipped`; statement `96.76%`,
  branch `94.81%`; contracts and product dependency audits PASS
- the following exact-head replay again passed `TEST_MYBEE_001` through
  `TEST_MYBEE_004` and the complete correction/accounting-approval UI path in
  `TEST_MYBEE_005`. Final Posting then failed closed because the legacy
  admission gate required the global `finance_approver` to also hold an
  OWNER/MANAGER/MEMBER Project grant. This contradicted the frozen routing
  contract; cleanup reported `zero_residue=true` and removed every container.
- accounting Posting now separates authority dimensions without weakening
  either boundary: fresh OA validates the Human principal, company, global
  `finance:journal:approve` scope, and final `finance_approver` role, while
  EOS independently validates the exact Project ID/Code, ACTIVE or CLOSING
  state, synchronized authorization projection, and source version. Ordinary
  Project actions still require their existing subject Project grant.
- the existing v1 Posting receipt remains wire-compatible. Its nested Project
  evidence records `AUTHORITY_ROLE:<role>` rather than pretending that the
  accounting approver is a Project member, and hashes the exact EOS Project
  context together with the fresh OA authorization revision.
- Project-context and downstream accounting focused regression: `221 passed`,
  `9 skipped`; combined authority/approval focused regression: `151 passed`,
  `2 skipped`
- post-separation EOS Slice Gate: `2905 passed`, `80 skipped`; statement
  `96.76%`, branch `94.81%`; all five gate commands PASS
- final exact-head installed replay used source revision `5008366e`, a complete
  nine-image canonical release set, and the verified AE product runtime. It
  passed `TEST_MYBEE_001` through `TEST_MYBEE_004`, then completed the
  accounting rejection, revision-scoped evidence amendment, resubmission,
  `finance_approver` approval, bounded Posting admission, and immutable
  Journal execution in `TEST_MYBEE_005`. Worker evidence reported no runtime
  execution failure and successfully finalized/published the background
  result, proving the Q5B authority boundary end to end.
- the resumed parent journey then stopped at a separate post-Posting boundary.
  The installed PA D12 execution had produced
  `ae.nsl_eos_project_work_code.rejected`, yielding a FAILED WorkResult; IA
  correctly refused to publish that FAILED result to the owner Workspace with
  `ae.workspace_result_lineage_invalid/RESULT_STATUS`. Cleanup again reported
  `zero_residue=true` and removed every canonical container.
- parent `W80-CA00Q.5` therefore remains open at PA WorkResult success semantics
  and IA result-publication alignment; it is no longer blocked by accounting
  approval routing, claim ownership, correction evidence, or Posting.

## Status

COMPLETE for `W80-CA00Q.5B`. Parent `W80-CA00Q.5` was resumed and reached the
separate PA WorkResult/IA publication blocker documented above.
