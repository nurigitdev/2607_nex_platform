# W80-CA00Q.2 Project Rejection, Correction, and Re-entry

## Objective

Close `TEST_MYBEE_002` through installed product paths: create a Project
application, reject its first submitted revision, append a corrected DRAFT,
resubmit it under the same request code, approve the new revision through the
organization committee, and activate exactly one Project.

## Product Journey

1. Product provisioning creates the Tenant business foundation, organization
   hierarchy, users, PRIMARY memberships, leadership positions, OA authority,
   and credentials.
2. Tenant Admin admits one replay-safe `PROJECT_APPLICATION` committee policy.
3. The requester saves a Project application and immutable attachment manifest.
4. Submission creates a revision-scoped approval case with immutable concrete
   approver bindings.
5. The first bound approver rejects revision 2 with a required reason.
6. The requester appends changed revision 3 under the same request code and
   resubmits it.
7. `TEAM_LEAD`, `GROUP_LEAD`, and `CEO` approve in order through their exact WC
   work items and fresh OA authority.
8. EOS creates one ACTIVE Project, synchronizes OA Project entitlement, and
   synchronizes one Project Agent.
9. OA, AE, WC, EOS, Web, and installed workers restart. The browser and
   database projections recover the same Project, approval cases, decisions,
   and checkpoint replay identity.

No Project, employee, Tenant, committee principal, or decision is seeded by
direct business-table writes. No fixture value is present in product runtime.
Remote model providers are outside this journey.

## Acceptance

- actual test PostgreSQL databases: `8`
- fresh migrations: `231`
- Playwright screenshots: `16`
- request code: one stable identity
- approval cases: revision 2 `REJECTED`, revision 3 `APPROVED`
- decisions: one rejection and three ordered approvals
- resulting Project: one `ACTIVE`
- OA entitlement and Project Agent synchronization: `IN_SYNC`
- restart and exact checkpoint replay: PASS
- isolated-schema residue: `0`
- NeX-EOS Slice Gate: `2868 passed, 80 skipped`
- coverage: statement `96.78%`, branch `94.88%`

## Evidence

- `reports/deployment/mybee-w80-ca00q2-project-reentry.json`
- `reports/deployment/mybee-w80-ca00q2-browser-evidence.json`
- `reports/mybee/w80-ca00q2-project-reentry/`
- `docs/slices/mybee_phase1_w80_ca00q2a_revision_scoped_project_approval_case_persistence.md`
- `docs/slices/mybee_phase1_w80_ca00q2b_project_committee_approver_authority.md`

## Status

CLOSED on 2026-12-08. `W80-CA00Q.3` may proceed without carrying Project
approval storage or authority debt forward.
