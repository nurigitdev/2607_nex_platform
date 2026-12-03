# W80-CA00N.6A: Installed Projection and Layout Closure

**Status:** COMPLETE

**Date:** 2026-12-03

**Database migration:** None

## Corrective Trigger

The W80-CA00M.10 installed screenshots were produced from an OCI release set
older than the current source baseline. They also exposed product gaps that a
fresh image alone would not close: BUSINESS_FORMAL summaries did not carry the
requester, Project code, amount, currency, and business date through the
EOS-to-WC-to-AE user projection; Workspace rendered voucher account codes as
one joined sentence; and access history had no bounded page.

## Product Closure

1. EOS emits a bounded, display-safe approval summary and a user-facing title.
   WC preserves that title and maps historical internal titles at read time.
2. AE validates the structured summary and projects requester, Project, amount,
   currency, date, account identity, and accounting lines without exposing raw
   JSON or inferring authority from prose.
3. Proposal amount, currency, and valid-until controls use stable responsive
   tracks. Korean date-only and audit timestamps render as `YYYY/MM/DD` and
   `YYYY/MM/DD HH:mm:ss` respectively.
4. Access history uses a 25-row client page over the existing Tenant-scoped
   response. No audit retention or storage contract changed.
5. Workspace renders the existing voucher result contract as a canonical
   debit/credit table with one currency header and balanced totals. The first
   two admitted account codes retain the established debit/credit ordering;
   account names are not invented when the v1 result contract does not provide
   them.
6. Screen capture blurs the active element and rejects a visible skip link.
   The skip link remains keyboard-accessible through `:focus-visible`.

## Installed Acceptance Contract

The exact-source installed journey must prove all of the following before this
Slice closes:

- proposal terms are non-overlapping and the valid-until value is
  `YYYY/MM/DD`;
- business approval contains admitted requester, Project, and amount fields and
  contains neither internal operation names nor raw JSON;
- approval request and business dates use the Korean display contract;
- access history shows no more than 25 rows and exposes page navigation;
- Workspace exposes an accessible `등록된 전표` table with debit, credit, and
  totals;
- no screenshot exposes `본문으로 건너뛰기`;
- the journey uses a clean exact-source OCI release set and retains restart,
  replay, SoD, cross-Tenant, and zero-residue acceptance.

## Focused Verification

- AE/EOS/WC approval projection regression: 187 passed, 2 protected skips.
- AE Web focused React regression: 41 passed.
- AE Web Node regression: 429 passed.
- TypeScript `typecheck:v2`: passed.
- AE Slice Gate: 7,342 passed, 57 protected skips; statement 96.46%,
  branch 94.58%.
- EOS Slice Gate: 2,732 passed, 78 protected skips; statement 96.64%,
  branch 94.55%.
- WC Slice Gate: 762 passed, 27 protected skips; statement 97.38%,
  branch 94.57%.
- AE Web Slice Gate: 297 passed; statement 97.78%, branch 97.28%.

## Protected Installed Acceptance

- Exact source revision:
  `e5b810d13dd613012240b6d5c6da3129ea25669e`.
- Canonical OCI release set: 9/9 images, 9/9 manifest digests, 9/9 non-root
  users, and 12/12 background checks passed.
- AE Web image:
  `nex-platform-canonical/nex-ae-web:e5b810d13dd6`, digest
  `sha256:8f68ccd4f7283a3fe9799301c89d09f53abbe5eb97d38f2917f410f744227a82`.
- AE product runtime image:
  `nex-platform-canonical/nex-ae-product-runtime:e5b810d13dd6`, digest
  `sha256:e12282641b4554caa2bb07b0866cbfbe40f7876a456a24a226241f7ba7e5672d`.
- Actual PostgreSQL, Qwen3.8-Flash-Next revision
  `hf:fc694b54fb0174e0913e6adf86691ef85a4ead47`, Docker Compose, and
  authenticated Playwright journey passed.
- The protected journey produced 15 screenshots, one immutable posted Journal,
  one acknowledged Workspace result, stable restart cardinality/lineage, and
  zero residue.
- Business approval retained the `DOCUMENT_SIGNOFF` purpose even when an
  accounting projection was available; the UI displayed the proposal-specific
  review message and did not expose the unrelated voucher-unavailable panel.

Evidence:

- `reports/deployment/mybee-w80-ca00m10-tenant-to-journal.json`
- `reports/deployment/canonical-platform-oci-image-build.json`
- `reports/deployment/canonical-platform-ae-runtime-image.json`
- `reports/mybee/w80-ca00m10-tenant-to-journal/`
