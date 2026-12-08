# W80-CA00Q.4 Independent Three-Stage Business Approval

## Objective

Close `TEST_MYBEE_004` through installed product paths: create a separate
higher-authority BusinessProposal, resolve an exact three-stage organization
route, activate each stage only after its predecessor, and retain one approved
document envelope with immutable authority and decision evidence.

## Product Boundary

- EOS organization ancestry resolves the concrete `TEAM_LEAD`, `GROUP_LEAD`,
  and `CEO` principals. OA remains the source of active identity, effective
  authorization, and authorization revision.
- The Browser does not select or manufacture approver authority. It submits
  the reviewed proposal and consumes only the ordered gates exposed to the
  currently authenticated principal.
- A requester cannot inspect or decide their own approval gate. An active but
  non-nominated business approver cannot inspect or decide another principal's
  gate. Later nominated stages remain invisible until the predecessor approves.
- Policy registration, decision replay, restart read-back, and envelope
  resolution are deterministic and idempotent.
- No Tenant, Project, employee, amount, proposal, case, or decision identifier
  was added to product runtime code. No table, queue, API field, or migration
  was added.

## Installed Journey

The exact-head canonical release set was installed against all eight actual
test PostgreSQL databases. The admitted Q4 runner composes the already closed
Q1-Q3 product stages in the same isolated journey, then performs:

1. three-stage policy registration and exact replay;
2. separate proposal creation, user review, attachment admission, and explicit
   submission of revision 2;
3. requester self-approval denial and requester inbox denial or empty result;
4. non-nominated approver detail and decision denial;
5. ordered `TEAM_LEAD -> GROUP_LEAD -> CEO` decisions by three distinct active
   principals while later stages remain inactive;
6. exact replay of all three decisions;
7. one ACTIVE approved-document envelope for the submitted revision;
8. OA, AE, WC, EOS, Web, and worker restart followed by durable read-back;
9. exact checkpoint replay and isolated-schema cleanup.

The database evidence fixes immutable decision hashes and authorization
revision hashes for all three stages. It also proves one revision-scoped case,
append-only proposal revisions, no active stage after approval, and one latest
approved envelope. The `TEST_MYBEE_004` receipt is `PASSED` for run
`ca00q4-20261208-04`.

## Verification

- actual PostgreSQL: 8 test databases, 231 current migrations
- canonical Docker Compose, OpenBao, RustFS, signed workers: PASS
- actual Playwright and restart acceptance: PASS
- retained screenshots: 36 total, including the policy, reviewed, submitted,
  three ordered decision, and approved states
- exact replay and zero isolated-schema residue: PASS
- remote provider contacted: no
- Q4 source admission tests: `4 passed`
- NeX-AE API regression: `7495 passed`, `57 skipped`
- AE statement coverage: `96.3984625512306%`, equal to the Q3 baseline
- AE branch coverage: `94.41685679774527%`, equal to the Q3 baseline
- NeX-EOS Slice Gate: `2878 passed`, `80 skipped`, commands `5/5`
- EOS statement coverage: `96.78922040423484%`, equal to the Q3 baseline
- EOS branch coverage: `94.88977955911824%`, equal to the Q3 baseline
- contract validation: 283 schemas, 323 examples, 261 negative examples,
  and 10 OpenAPI documents
- Golden transition and demo-product dependency audits: PASS
- tiered quality threshold float serialization regression: `28 passed`

The tiered quality runner now preserves the shortest round-trip representation
of a non-integral float threshold. This prevents an exact baseline from being
rounded upward and falsely failing while retaining compact integer thresholds.

## Evidence

- `reports/deployment/mybee-w80-ca00q4-three-stage-approval.json`
- `reports/deployment/mybee-w80-ca00q4-browser-evidence.json`
- `reports/mybee/w80-ca00q4-three-stage-approval/`
- `reports/quality/w80-ca00q4-nex-ae-api.coverage.json`
- `reports/quality/w80-ca00q4-nex-eos.coverage.json`
- release-set digest
  `sha256:419be48c5b6dad69b2b7675fd1118a0aac56e32a7186fe3ed678b729f4311f7d`

## Status

CLOSED on 2026-12-08. `W80-CA00Q.5` may proceed without carrying three-stage
activation, nominated-principal authority, replay, restart, or coverage debt
forward.
