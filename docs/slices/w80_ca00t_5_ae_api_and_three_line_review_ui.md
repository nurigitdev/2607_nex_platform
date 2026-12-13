# W80-CA00T.5: AE API and Three-Line Review UI

## Status

COMPLETE

## Product Boundary

- EOS proposal preview now exposes a typed `eos_approval_line_preview.v1`
  projection with separate `APPROVAL`, `CONSENT`, and `REFERENCE` lines and a
  deterministic `line_preview_hash`.
- The legacy `required_stages` projection remains available. Existing
  approval-only documents are therefore readable without rewriting submitted
  evidence.
- AE admits `REFERENCE` as a non-decidable participation type. Its detail
  projection returns no approve/reject actions and never exposes claim,
  accounting-correction, or decision controls.
- Existing decision gates remain blocking and continue to use fresh OA
  authority, SoD, owner, Tenant, and attachment authorization boundaries.
- AE Web renders the three lines independently with the requester-excluded
  maxima: approval four, consent five, and reference five. Submission keeps
  the existing compatible command while showing that all three lines become
  immutable after submit.
- This Slice does not synthesize finance or HR policy participants. Project
  Budget and catalog policy binding remains the explicit responsibility of
  W80-CA00T.6.

## Quality-Gate Reconciliation

The tiered Slice Gate previously appended Python coverage flags and a coverage
threshold check even for profiles with no Python coverage owner, including
`nex-ae-web`. The planner now records whether coverage is enabled:

- Python owner profiles retain the existing statement and branch thresholds;
- coverage-less Web/platform profiles run owned regression plus contract,
  Golden Journey transition, and product dependency audits;
- an explicit Python coverage target still enables coverage for such a
  profile; and
- gate evidence records `coverage_report: null` instead of naming a report
  that was never produced.

## Verification

- Focused Python regression: `64 passed`.
- Extended AE/EOS regression: `91 passed`, `1 skipped`.
- AE Web focused React regression: `33 passed`.
- AE Web typecheck and production build: PASS. The pre-existing bundle-size
  warning remains non-blocking.
- Tiered gate planner regression: `29 passed`.
- EOS Slice Gate: PASS; statement `96.81%`, branch `94.95%`.
- AE API Slice Gate: `7,735 passed`, `58 skipped`; statement `96.50%`, branch
  `94.42%`.
- AE Web Slice Gate: `297 passed`; contract validation, transition audit, and
  product dependency audit PASS.

## Deferred Boundary

W80-CA00T.6 must bind authoritative Project Budget finance participation and
catalog document policies into the generic line model. No Tenant, Project,
document type, approver, ratio, or scenario fixture was added in this Slice.
