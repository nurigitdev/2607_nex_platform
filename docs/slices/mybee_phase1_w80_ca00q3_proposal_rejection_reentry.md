# W80-CA00Q.3 Proposal Rejection, Correction, and Two-Stage Approval

## Objective

Close `TEST_MYBEE_003` through installed product paths: create and review a
BusinessProposal, reject its first submitted revision with a required reason,
append a corrected DRAFT, resubmit it, approve the corrected revision through
two ordered organization stages, and retain exactly one latest approved
document envelope.

## Product Boundary

- A rejected BusinessProposal remains terminal evidence for its original
  revision and approval case. Correction appends a new DRAFT revision and
  creates a distinct revision-scoped case.
- AE Web permits editing only `DRAFT` and `REJECTED` proposals. Correction is
  an explicit revision save followed by an explicit submit; rejection never
  mutates or reopens the old case.
- EOS organization ancestry owns `PART_LEAD`, `TEAM_LEAD`, `GROUP_LEAD`, and
  `CEO` position resolution. OA remains the source of active identity, scopes,
  and authorization revision. Effective document-signoff authority combines
  these sources without copying organization positions into OA roles.
- A terminal EOS approval receipt resumes Product Coordinator only when a
  registered generalized Product wait exists. A valid menu/manual proposal
  without such a wait is admitted with `product_resume.matched=false`; a
  registered wait with drift or unavailable event admission still fails
  closed.
- No Tenant, Project, employee, approver, amount, or case identifier was added
  to product runtime code. No new queue, table, or migration was required.

## Installed Journey

The exact-head canonical release set and AE product runtime were installed
against all eight actual test PostgreSQL databases. The journey composed the
already closed `TEST_MYBEE_001` and `TEST_MYBEE_002` stages, then performed:

1. proposal policy registration with two ordered organization stages;
2. initial review and explicit submission of revision 2;
3. first-stage rejection with a mandatory reason;
4. corrected DRAFT revision 3 and explicit resubmission;
5. ordered `TEAM_LEAD -> GROUP_LEAD` approval by distinct principals;
6. one ACTIVE approved-document envelope for revision 3;
7. OA, AE, WC, EOS, Web, and worker restart;
8. exact checkpoint replay, durable read-back, and isolated-schema cleanup.

The database evidence proves two distinct revision-scoped cases, one rejection
decision on revision 2, two approval decisions on revision 3, append-only
revision history, no envelope for the rejected revision, and one latest
approved envelope. The receipt `TEST_MYBEE_003` is `PASSED` for run
`ca00q3-20261208-27`.

## Verification

- actual PostgreSQL: 8 test databases, 231 current migrations
- canonical Docker Compose, OpenBao, RustFS, signed workers: PASS
- Playwright and restart acceptance: PASS
- retained screenshots: 28 total, including 12 proposal-stage screenshots
- exact replay and zero isolated-schema residue: PASS
- remote provider contacted: no
- NeX-AE API Slice Gate: `7493 passed`, `57 skipped`, commands `6/6`
- AE statement coverage: `96.39846%`, above prior `96.39724%`
- AE branch coverage: `94.41686%`, equal to prior baseline
- NeX-EOS Slice Gate: `2878 passed`, `80 skipped`, commands `5/5`
- EOS statement coverage: `96.78922%`, above prior `96.78241%`
- EOS branch coverage: `94.88978%`, above prior `94.87805%`
- changed EOS authority module: statement and branch coverage `100%`
- AE Web Python ownership regression: `297 passed`
- AE Web React regression: `234 passed`; typecheck and production build PASS
- Ruff and `git diff --check`: PASS

The generic tiered Web wrapper has no Python coverage target for the
`nex-ae-web` profile and therefore cannot create its requested coverage JSON.
This is a pre-existing gate-tooling gap, not a product failure. The changed
TSX branch is exercised by DRAFT, REJECTED, and non-editable proposal tests and
by the installed Playwright journey. The historical `97.78% / 97.28%` report
measures Python Web smoke helpers rather than React source and is not claimed
as React coverage evidence here.

## Evidence

- `reports/deployment/mybee-w80-ca00q3-proposal-reentry.json`
- `reports/deployment/mybee-w80-ca00q3-browser-evidence.json`
- `reports/mybee/w80-ca00q3-proposal-reentry/`
- `reports/quality/w80-ca00q3-nex-ae-api.coverage.json`
- `reports/quality/w80-ca00q3-nex-eos.coverage.json`
- release-set digest
  `sha256:419be48c5b6dad69b2b7675fd1118a0aac56e32a7186fe3ed678b729f4311f7d`
- installed product source revision `3e250c6fdf15`

## Status

CLOSED on 2026-12-08. `W80-CA00Q.4` may proceed without carrying proposal
revision, organization authority, or approval-receipt delivery debt forward.
