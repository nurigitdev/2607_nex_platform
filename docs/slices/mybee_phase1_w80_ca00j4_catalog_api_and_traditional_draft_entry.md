# W80-CA00J.4 Catalog API and Traditional Draft Entry

## Status

IMPLEMENTED / FOCUSED GATE PASSED

## Product Boundary

- EOS exposes service-token-protected catalog and owner-scoped electronic
  approval document APIs.
- AE exposes the same capabilities only through an authenticated same-origin
  facade. Browser code neither receives a service token nor calls EOS
  directly.
- Human company selection uses `company_code`; EOS resolves the active legal
  entity and retains UUID only as an internal foreign key.
- Category/search selection, declarative schema-driven fields, save/revise,
  approval preview, exact approver selection, explicit submit, draft cancel,
  and lifecycle status are available in the authenticated Web shell.
- Menu entry and IA-assisted entry share
  `ElectronicApprovalDraftCommand`; no second document aggregate or draft
  contract was introduced.
- Project Code is rendered and validated only according to the selected
  catalog definition's `REQUIRED`, `OPTIONAL`, or `FORBIDDEN` policy.

## Authority And Submission

- Preview reads the exact definition and an ACTIVE approval policy, resolves
  optional active Project authority, and obtains fresh OA candidates.
- Requester exclusion, position matching, candidate deduplication, ordered
  stages, and one approver per stage fail closed.
- Selection binds policy, candidate evidence, document revision, content, and
  approval line with semantic hashes.
- Submit re-runs preview, admits only the exact immutable revision, and creates
  the canonical scoped `DOCUMENT_SIGNOFF` approval request. No fixture
  approver, tenant rule, Project count, or scenario value exists in product
  code.
- W80-CA00J.4 owns submission initiation. Terminal non-financial approval and
  rejection projection through WC/EOS is a W80-CA00J.6 protected-closure
  responsibility; an amount-oriented receipt must never be fabricated for a
  non-financial document.

## Contracts

- EOS canonical routes:
  `/internal/v1/electronic-approval/catalog*` and
  `/internal/v1/electronic-approval/documents*`.
- AE same-origin routes:
  `/api/v1/electronic-approval/catalog*` and
  `/api/v1/electronic-approval/documents*`.
- Canonical EOS/AE OpenAPI documents include catalog, create/list/get/revise,
  preview, line selection, submit, and cancel operations.
- No DB migration, queue, or approval persistence structure was added.

## Verification

- EOS Slice Gate: `2,542 passed, 70 skipped`; statement `96.47%`, branch
  `94.33%`; workflow `99.47%/98.44%`, API `100%/100%`.
- AE Slice Gate: `7,175 passed, 57 skipped`; statement `96.34%`, branch
  `94.47%`; electronic-approval facade `100%/100%`.
- Contract/admission/registry focused regression: `158 passed`.
- Web client and traditional-entry component tests: `5 passed`.
- TypeScript typecheck and OpenAPI validation: passed.
- Protected PostgreSQL, WC terminal projection, and Playwright evidence remain
  explicitly assigned to W80-CA00J.6.

## Handoff

W80-CA00J.5 may replace local amount presentation with the shared five-currency
MoneyInput/formatter. It must not alter this document aggregate or reintroduce
amount fields into non-financial forms.
