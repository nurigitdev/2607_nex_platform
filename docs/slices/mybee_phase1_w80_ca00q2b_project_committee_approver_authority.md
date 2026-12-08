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
- NeX-EOS exact-head Slice Gate: `2868 passed, 80 skipped`.
- Statement coverage: `96.78%`.
- Branch coverage: `94.88%`, above the prior `94.85%` baseline.
- `approver_resolution.py` and the organization ancestry resolver both reached
  statement and branch coverage `100%`.
- Ruff and `git diff --check`: PASS.

## Installed Acceptance

The exact-head canonical installation passed against all eight actual test
PostgreSQL databases, 231 fresh migrations, Docker Compose, OpenBao, RustFS,
and Playwright. The release set contained all nine canonical images plus the
verified AE product runtime image. No remote provider was required or
contacted.

The installed journey resolved and activated `TEAM_LEAD -> GROUP_LEAD -> CEO`
from the Project Manager's organization ancestry. Revision 2 was rejected by
its concrete first-stage approver. The corrected revision 3 was approved by
all three distinct bound principals. WC evidence contained concrete approver
and organization scope for every work item.

The acceptance retained one request code, two immutable approval cases, one
ACTIVE Project, synchronized OA entitlement, and one synchronized Project
Agent. Restart preserved Project, decision, and approval-case identity; the
checkpoint replay was exact. Sixteen Playwright screenshots were retained and
all eight isolated schemas were removed with residue count zero.

The first installed attempt also found that the Q1 test runner incorrectly
derived organization authority effective dates from a future Project start
date. The runner now injects the provisioning effective date independently;
Project schedule data cannot activate or deactivate organization authority.

Evidence:

- `reports/deployment/mybee-w80-ca00q2-project-reentry.json`
- `reports/deployment/mybee-w80-ca00q2-browser-evidence.json`
- `reports/mybee/w80-ca00q2-project-reentry/`
- release-set digest
  `sha256:05dd61e2b3be4861209ad9ce52bd295d0add8d64226c30ac58e1fd285974b970`
- code/image source revision `6d3a9fb07b8f`

## Status

CLOSED on 2026-12-08. The parent `W80-CA00Q.2` installed Project rejection,
correction, resubmission, final approval, restart, and replay journey is also
closed.
