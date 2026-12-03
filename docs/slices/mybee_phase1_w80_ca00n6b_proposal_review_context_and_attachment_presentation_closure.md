# W80-CA00N.6B: Proposal Review Context and Attachment Presentation Closure

**Status:** COMPLETE

**Date:** 2026-12-04

**Database migration:** `2560_eos_document_signoff_review_display.sql`

## Corrective Trigger

The installed proposal flow did not preserve enough user-facing context for an
approver to perform a meaningful review. The authoring surface separated
purpose and justification, did not accept the attachments normally required by
the business process, and did not make the linked Project prominent. The WC
inbox also exposed neither the submitted proposal title nor its request time,
while its detail projection could not show the exact title, content, and
attachments admitted at submission.

## Product Closure

1. The proposal editor presents the resolved Project registration code in a
   dedicated context banner. The browser continues to submit the stable Project
   identity required by the existing EOS contract.
2. The author enters one `content` value. The compatibility adapter supplies
   that same admitted value to the existing purpose and business-justification
   fields, so no public proposal command is broken or ambiguously inferred.
3. The proposal editor accepts multiple files through the existing owner-scoped
   AE private attachment batch. It reuses the established size, count, media,
   hash, zero-residue, and authorization controls; no second attachment table or
   queue was added.
4. EOS document signoff context v3 persists a bounded immutable display
   snapshot containing title, content, attachment identities, object references,
   sizes, media types, and hashes. The migration adds only the JSONB snapshot to
   the existing signoff context table.
5. WC preserves the work-item creation time and derives the inbox title from the
   admitted proposal display title. Historical or malformed summaries retain a
   bounded Korean fallback.
6. AE resolves the review display from EOS only after the current WC gate has
   authorized the owner. Attachment bytes remain in private storage and stream
   through a gate-scoped AE route; WC and EOS never receive the binary payload.
7. The approval list shows proposal title and submission time. The approval
   detail shows the exact submitted title, content, Project code, and authorized
   attachment links without exposing raw JSON or internal object references.

## Fail-Closed Boundaries

- display snapshots reject unknown fields, unsupported schemas, duplicate
  attachment identities, incomplete review identities, invalid sizes, blank
  content, and control characters;
- attachment download requires browser authorization, Tenant/gate ownership,
  an admitted EOS review manifest, and matching private-storage ownership;
- missing historical display context yields a bounded unavailable state rather
  than guessed proposal content;
- Project, owner, Tenant, signoff, and immutable attachment hash semantics are
  unchanged.

## Verification

- Backend focused regression: 143 passed, 1 protected skip.
- AE Web focused React regression: 26 passed; TypeScript typecheck passed.
- Additional EOS malformed and fail-closed regression: 12 passed.
- Business proposal validation regression: 26 passed, 1 protected skip.
- WC projection regression: 16 passed.
- Actual AE/EOS/WC/OA PostgreSQL migration, replay, and zero-residue smoke:
  1 passed.
- AE Slice Gate: statement 96.99%, branch 94.79%.
- EOS Slice Gate: 2,749 passed, 78 protected skips; statement 96.75%, branch
  94.63%.
- WC Slice Gate: 764 passed, 27 protected skips; statement 97.39%, branch
  94.61%.
- AE Web Slice Gate: 297 passed; statement 97.78%, branch 97.28%.

## Deferred Scope

This Slice does not add installed Playwright journey evidence, attachment
preview generation, malware scanning, OCR, or a new document-storage service.
Those capabilities remain separate protected product boundaries. The accepted
files are downloadable evidence for human review under the current private
storage contract.
