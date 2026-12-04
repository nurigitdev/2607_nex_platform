# W80-CA00N.6C: Voucher Evidence Presentation and Accounting Review Attachment Closure

**Status:** CLOSED

**Date:** 2026-12-04

**Database migration:** None

## Corrective Trigger

The installed SpendExecution journey already stored receipt and tax-invoice
objects in AE private object storage and preserved immutable evidence metadata
in EOS. The owner voucher-review response and the accounting approval display,
however, did not project that evidence. Requesters therefore could not inspect
the supporting evidence before accounting submission, and accounting approvers
received a voucher-shaped document without the evidence needed for review.

## Product Closure

1. EOS resolves the VoucherCandidate's immutable SpendExecution lineage and
   projects its admitted evidence metadata in owner-scoped voucher drafts and
   accounting review documents.
2. Evidence-set hash drift, cross-candidate linkage, malformed metadata, and
   missing authoritative SpendExecution state fail closed.
3. AE removes private `object_ref` values from every browser response and emits
   only display-safe metadata plus owner- or approval-gate-scoped content and
   download routes.
4. Requester evidence reads re-fetch the owner-scoped VoucherCandidate before
   opening the private object. Accounting reads re-authorize the approval gate
   and re-fetch the authoritative EOS accounting projection before opening it.
5. The Voucher review page shows a `지출 증빙` section before journal lines.
   The existing approval evidence component shows the same evidence under
   `첨부 근거` to the accounting approver.
6. The protected Playwright journey now requires the deterministic receipt PDF
   to be visible with open and download actions in both review surfaces. Both
   BUSINESS_FORMAL and NSL_WRITE accounting-document receipts retain the
   observed evidence filename.
7. Exact-head live acceptance exposed and closed a repository-shape mismatch:
   `SpendExecution` does not persist an `evidence_set_hash` column. EOS now
   recomputes that canonical hash from the immutable evidence rows with the
   existing `spend_evidence_set_hash()` helper before comparing it with the
   VoucherCandidate binding. Both owner and accounting projections use the
   same fail-closed calculation.

## Security And Compatibility

- No new table, queue, or object-store contract was introduced.
- Existing AE private filesystem or S3/RustFS-compatible object storage remains
  the binary SoR; PostgreSQL continues to hold immutable evidence metadata and
  hashes.
- Browser responses never expose private storage references.
- Owner, Tenant, approval-gate, and fresh EOS authority boundaries are checked
  again for every content read.
- Existing proposal attachment review and historical accounting projections
  without evidence remain compatible.
- The additive OpenAPI changes are rebound through the canonical MyBee
  platform lock, EOS tool-contract admission, Skill manifests, product bundle
  locks, and W70 foundation receipt.

## Verification

- Focused AE/EOS Python regression: 71 passed.
- AE Web focused React regression: 8 passed; full React regression: 219 passed.
- Protected runner contract regression: 15 passed.
- OpenAPI and signed tool-contract reconciliation: 45 passed.
- AE Slice Gate: 7,346 passed, 57 protected skips; statement 96.44%,
  branch 94.40%; product statement 96.94%, product branch 94.67%.
- EOS Slice Gate: 2,751 passed, 78 protected skips; statement 96.57%,
  branch 94.40%.
- Corrective EOS/AE evidence-lineage regression: 96 passed; runner diagnostic
  regression: 10 passed; Ruff: passed.
- TypeScript typecheck and production build: passed. The existing AE Web
  tiered wrapper cannot create a coverage JSON because its service profile has
  no coverage target; React correctness is covered by the focused and full
  Vitest runs without reusing a stale coverage artifact.
- Exact-head canonical OCI release set: 9/9 images, 12 background process
  checks, non-root and complete-release-set admission passed.
- Actual PostgreSQL, Docker Compose, Qwen3.8 remote generation, and
  authenticated Playwright installed journey: passed.
- Journey result: `JOURNAL_SUCCESS` / `SUCCEEDED`; one VoucherCandidate, two
  balanced accounting documents, and the same `receipt-tenant-journal.pdf`
  evidence were observed at BUSINESS_FORMAL and NSL_WRITE review boundaries.
- Protected evidence reads returned HTTP 200, `application/pdf`, and the
  expected PDF signature from the authenticated browser context.
- Screen evidence: 15 captures in total, including 10 transaction-stage
  captures; replay/restart, cross-Tenant denial, and zero-residue checks passed.

## Evidence

- `reports/quality/w80-ca00n6c-ae-slice-gate.json`
- `reports/quality/w80-ca00n6c-eos-slice-gate.json`
- `reports/deployment/canonical-platform-oci-image-build.json`
- `reports/deployment/canonical-platform-ae-runtime-image.json`
- `reports/deployment/mybee-w80-ca00n6c-voucher-evidence-live-final-r2.json`
- `reports/deployment/mybee-w80-ca00m10-browser-evidence.json`
- `reports/mybee/w80-ca00n6c-voucher-evidence-live-final-r2/`
