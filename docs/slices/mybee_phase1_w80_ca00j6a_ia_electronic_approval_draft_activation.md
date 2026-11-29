# W80-CA00J.6A IA Electronic Approval Draft Activation Closure

## Status

COMPLETE / AE SLICE GATE AND LIVE ACCEPTANCE PASSED

## Product Boundary

- The canonical intent is
  `GENERAL.ELECTRONIC_APPROVAL_DOCUMENT.CREATE`.
- IA candidates carry only generic catalog selectors and typed field values.
- The activator resolves an exact active definition from EOS rather than
  embedding document names, tenant mappings, or scenario fixtures.
- IA and menu entry use the same protected EOS DRAFT facade and command.
- Activation stops at owner review with `automatic_submission=false`.
- Financial proposals and specialized aggregates remain on their established
  product paths.

## Clarification Contract

- Missing, ambiguous, inactive, retired, unsupported, incomplete, and
  schema-drift requests fail before mutation.
- Safe admission failures return `422 CLARIFICATION_REQUIRED` and a bounded
  Korean user-facing request for a more specific type or missing value.
- Transport, endpoint, provider, and stack details remain masked.
- Replay derives the same document and revision identities from tenant and
  durable WorkIntent identity.

## Implementation

- Added a generic electronic-approval domain intent activator and EOS client
  composition.
- Registered the activator independently of optional product capability
  bundles so installed IA entry is always available when its EOS authority is
  configured.
- Hardened semantic admission and chat projection for safe clarification.
- Promoted the active intent-candidate prompt to `v15`; catalog payload fields
  must use `field_<catalog_key>` names such as `field_details`.
- Reconciled AE active-import and Golden A retirement baselines with the new
  installed product modules.
- Added no database migration, queue, table, automatic submit path, or
  document-specific product mapping.

## Verification

- New activation test module: `33 passed`; statement coverage `100%`.
- Prompt, persistence, and route regression after live contract hardening:
  `95 passed`.
- AE Slice Gate: `7,209 passed`, `57 skipped`.
- AE statement coverage: `96.36%`; branch coverage: `94.50%`.
- Contract validation: `280` schemas, `322` examples, `260` negative
  examples, and `10` OpenAPI documents passed.
- AE ownership audit: `209` modules, `119` active-graph modules; product
  statement/branch coverage `96.94%` / `94.78%`.
- Actual EOS PostgreSQL smoke: `1 passed`.

## DGX Live Evidence

- Provider model: `Qwen3.8-Flash-Next`.
- Immutable revision:
  `hf:fc694b54fb0174e0913e6adf86691ef85a4ead47`.
- Exact Korean type request produced the canonical operation, no
  clarification, and only admitted base or `field_*` parameters.
- Ambiguous type request produced `CLARIFICATION_REQUIRED`, no document-type
  guess, and two bounded clarification questions.
- No API key, raw prompt, provider endpoint, or generated private content is
  retained in this evidence.

## Handoff

W80-CA00J.6 may now run the parent PostgreSQL, authenticated Playwright, replay,
restart, zero-residue, and Repository Full Gate closure. The parent Slice must
not reintroduce an IA-only DRAFT implementation or automatic submission.
