# W80-CA00U.4A Project Application Three-Line Revision and Reference Delivery Closure

## Status

- Status: IMPLEMENTED / PROTECTED POSTGRESQL GATE PASSED
- Parent: `W80-CA00U.4`
- Journey: `TEST_MYBEE_002`
- Next Slice: resume `W80-CA00U.4`

## Objective

Bind selected Project reference recipients to the immutable Project application
revision, freeze the complete Project approval line through the existing generic
approval-line persistence, and deliver non-blocking references through the
existing WC approval work-item boundary.

This Slice does not replace the existing Project committee approval state
machine. It closes the missing three-line revision and reference-delivery
boundary required before the parent Project rejection, re-entry, Budget, and
atomic activation journey can resume.

## Implementation

### Project revision binding

- `reference_subject_ids` is part of the immutable Project application payload,
  request hash, revision, AE facade, OpenAPI contract, and review projection.
- A revision accepts at most five unique reference recipients.
- The applicant cannot be a reference recipient.
- The Web selector omits the applicant and displays the selected non-blocking
  references before submission.
- Direct API calls remain protected by EOS validation even if a client bypasses
  the Web restrictions.

### Generic approval-line reuse

- Project approval resolves the existing organizational `APPROVAL` and finance
  or expert `CONSENT` stages as before.
- The resolved blocking stages and selected `REFERENCE` recipients are frozen
  together in the existing `eos_approval_line_revision` and
  `eos_approval_line_entry` structures.
- Approval-line persistence participates in the same EOS transaction as the
  Project approval case by using the new session-aware freeze boundary.
- The Project approval hash binds the generic line revision identity and
  semantic hash.
- Existing Project stage bindings remain the authoritative blocking progression
  state, preserving compatibility with current committee decision and replay
  behavior.

### Authority and delivery

- Every selected reference recipient is fresh-validated against OA before the
  approval case is admitted.
- Inactive, denied, cross-Tenant, malformed, or unavailable authority fails
  closed with typed behavior.
- A reference recipient cannot duplicate the applicant or a resolved blocking
  approver.
- The existing WC approval-line router now supports reference-only publication.
  It creates only `REFERENCE` work items and does not duplicate the Project
  committee work items already created by the Project approval service.
- Reference delivery remains non-blocking. Replay returns the existing WC item
  instead of creating another item.

### Compatibility and storage

- No database migration, new table, new queue, or scenario-specific worker was
  introduced.
- Existing Project revisions without `reference_subject_ids` remain readable as
  an empty reference line.
- Existing approval receipts remain readable when no generic line revision is
  present; new receipts expose both `approval_line_revision` and
  `reference_publication` evidence.

## Protected Evidence

The dedicated protected smoke uses actual `nex_eos_test`, `nex_wc_test`, and
`nex_oa_test` PostgreSQL identities and migration admission. It creates an
isolated EOS schema, performs the Project approval through product services,
and verifies:

- exactly one generic approval-line revision;
- one blocking entry and one non-blocking reference entry;
- one existing Project blocking WC item and one generic WC reference item;
- deterministic replay with no duplicate EOS or WC rows; and
- isolated-schema and WC test residue cleanup.

Result: `1 passed`.

## Regression and Coverage

- Focused EOS regression: `212 passed, 4 skipped`.
- Focused AE regression: `104 passed`.
- AE Web focused tests: `13 passed`.
- AE Web typecheck and production build: PASS.
- EOS owner Slice Gate: `3250 passed, 88 skipped`; statement `96.74%`, branch
  `94.71%`.
- AE owner Slice Gate: `7743 passed, 58 skipped`; statement `96.30%`, branch
  `94.11%`.
- Ruff and `git diff --check`: PASS.
- Existing Web bundle-size and module-level `use client` warnings remain
  non-blocking backlog items.

## Closure

The Project application revision now immutably binds its selected reference
recipients, and the installed approval request freezes APPROVAL, CONSENT, and
REFERENCE lines without introducing a parallel Project-specific line model.
WC reference publication is owner-safe, non-blocking, and replay-safe.

`W80-CA00U.4A` is complete. The parent `W80-CA00U.4` can resume with Project
rejection, corrected revision, resubmission, composite Budget approval, and
atomic Project/Budget activation acceptance.
