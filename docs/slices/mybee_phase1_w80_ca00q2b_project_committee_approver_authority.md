# W80-CA00Q.2B Project Committee Approver Resolution and OA Authority Alignment

## Objective

Close the installed Project committee routing gap without copying EOS
leadership positions into OA roles. Project approval stages now resolve a
concrete approver from authoritative organization data before WC publication,
while OA remains the source of fresh identity status and `approval:decide`
authorization.

## Product Boundary

- EOS organization units, primary memberships, positions, and effective
  position assignments are the authority for `PART_LEAD`, `TEAM_LEAD`,
  `GROUP_LEAD`, and `CEO` committee resolution.
- Resolution starts from the Project Manager's active PRIMARY organization
  membership and walks its active parent ancestry. Missing, inactive, cyclic,
  ambiguous, or unavailable organization state fails closed.
- Every policy stage is resolved before the approval case is admitted. The
  concrete OA user, organization scope, position assignment, source
  membership, versions, resolution hash, and timestamp are stored as an
  immutable stage binding.
- WC receives both the human-readable target role and the exact
  `target_approver_ref`/`target_org_scope_ref`. WC visibility and decision
  admission therefore do not depend on an OA role named after an EOS position.
- At decision time EOS requires the exact resolved principal and fresh OA
  `approval:decide` authorization. Applicant self-approval and cross-Tenant
  decisions remain denied.
- Stage advancement uses the immutable binding captured for the approval case,
  not a mutable policy or current organization lookup. Replay therefore keeps
  the original authority meaning.
- Resolver output is independently admitted by EOS: Tenant, requester,
  Project Manager scope, stage identity, position, references, semantic hash,
  and resolution reference must all match.
- No Tenant, Project, employee, committee, or live-journey fixture value was
  added to product runtime code.

## Persistence

Migration `2564_eos_project_committee_stage_binding.sql` adds
`eos_project_app_stage_binding`. Its composite foreign key binds every stage to
one revision-scoped approval case. Update and delete are rejected by a database
trigger, and one principal cannot occupy multiple stages in the same case.

Historical terminal cases remain readable. A legacy pending case without a
stage binding fails closed rather than reconstructing authority from current
organization state.

## Verification

- Focused Project approval and approver-resolution regression: `153 passed, 3
  skipped`.
- Actual `nex_eos_test` PostgreSQL fresh migration and `2562 -> 2563 -> 2564`
  upgrade smoke: `2 passed` with isolated-schema zero residue.
- NeX-EOS Slice Gate: `2867 passed, 80 skipped`.
- Statement coverage: `96.78%`; one additional covered projection branch is
  present after this recorded gate and is expected to restore at least the
  prior `96.79%` baseline on the final exact-head run.
- Branch coverage: `94.86%`, above the prior `94.85%` baseline.
- Ruff and `git diff --check`: PASS.

## Installed Acceptance

Pending exact-head canonical image build and the parent `W80-CA00Q.2`
Project rejection, correction, resubmission, and approval journey. The final
receipt must prove committee visibility for resolved approvers, one stable
request code, two immutable approval cases, one ACTIVE Project, restart/replay,
cross-role denial, and zero residue.

## Status

IMPLEMENTATION LOCKED on 2026-12-08. Installed acceptance remains open before
the parent `W80-CA00Q.2` can close.
