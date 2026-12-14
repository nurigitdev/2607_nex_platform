# W80-CA00U.5A BusinessProposal Three-Line Product Activation Closure

## Scope

This Slice activates the generic `APPROVAL`, `CONSENT`, and `REFERENCE` line
foundation for ordinary BusinessProposal without introducing a proposal-only
approval engine. EOS remains the policy and immutable line authority, OA the
principal authority, WC the decision/claim/reference routing owner, and AE the
protected facade and Web owner.

## Implementation

- BusinessProposal preview resolves approval and consent policy stages through
  the generic authority service and projects selectable references.
- Selection freezes one existing generic approval-line revision per proposal
  revision and retains the historical approval-only projection.
- Scoped approval nominations admit direct consent and authority-role-pool
  consent while reference delivery remains non-blocking.
- Lifecycle submission and replay compare the complete generic selection and
  return line-revision and reference-delivery receipts.
- Reference replay derives its routing instant from immutable persisted
  `submitted_at`; missing, malformed, or timezone-naive values fail closed.
- AE Web supports direct/role-pool consent and reference selection. The live
  runner claims role-pool consent before waiting for the decision panel.
- The Q3/Q4 composition admits the protected v2 profile and uses profile-driven
  actors, policy stages, amounts, Projects, and reference recipients.

No database migration, queue, table, worker, scenario identity, fixed Tenant,
or fixed participant was added.

## Verification

- focused backend/API/runner regression: `33 passed`
- final Q3/Q4 runner regression: `7 passed`
- dedicated actual EOS PostgreSQL smoke: PASS
- AE Web ownership regression: `297 passed`
- EOS Slice Gate: `3,258 passed`, `88 skipped`, commands `5/5`
- EOS statement coverage: `96.62692547705849%`
- EOS branch coverage: `94.38908659549229%`
- contract validation: 286 schemas, 325 examples, 262 negative examples, 10
  OpenAPI documents
- canonical OCI release set: 9 artifacts, 9 manifests, 9 non-root images, 12
  background checks
- actual eight-database PostgreSQL, authenticated Playwright, restart, and
  exact replay: PASS
- retained screenshots: 39
- zero isolated-schema and Compose residue: PASS

## Evidence

- `reports/deployment/mybee-w80-ca00q4-three-stage-approval.json`
- `reports/deployment/mybee-w80-ca00q4-browser-evidence.json`
- `reports/mybee/w80-ca00q4-three-stage-approval/`
- `reports/quality/w80-ca00u5a-eos-slice-gate.json`
- `reports/deployment/canonical-platform-oci-image-build.json`
- `reports/deployment/canonical-platform-ae-runtime-image.json`
- tested source revision: `e07ed07cd068f5f200ca1b1b94fea99286e9d126`
- release-set digest:
  `sha256:40147a9638de3be4f39a587aff5af8447a079ed4378ee8c59e7ae03a0cc403b4`

## Decision

`W80-CA00U.5A` is CLOSED. The parent `W80-CA00U.5` may resume its own
acceptance-matrix and closure review; it is not closed implicitly by this
corrective Slice.
