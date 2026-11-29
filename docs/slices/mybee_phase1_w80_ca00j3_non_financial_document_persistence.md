# W80-CA00J.3 Non-Financial Document Persistence

## Status

IMPLEMENTED / ACTUAL POSTGRESQL SMOKE PASSED / CHECKPOINT PASSED

## Product Boundary

- Added a dedicated non-financial electronic-approval aggregate instead of
  forcing leave, attendance, legal, HR, and general documents into the
  amount-oriented `BusinessProposal` contract.
- A new document can be created only from an effective ACTIVE catalog
  definition whose aggregate class is `NON_FINANCIAL_APPROVAL`.
- Project Code remains nullable and is enforced by the selected catalog
  definition's `REQUIRED`, `OPTIONAL`, or `FORBIDDEN` policy.
- Title, declarative template payload, attachment manifest, template digest,
  definition digest, payload hash, and content hash are retained per revision.
- Revision history is append-only. Aggregate identity, owner, company, and
  definition cannot be rewritten through revision commands.
- Draft revision, explicit submit, approval/rejection receipt application, and
  draft cancellation are optimistic-locking and replay-safe.
- Catalog retirement blocks new documents but does not break exact replay of
  an already persisted document.
- Owner and tenant boundaries fail closed. No direct-create route, approval
  queue, or duplicate approval table was introduced.

## Storage

Migration `2554_eos_electronic_approval_document` adds:

- `eos_ea_document`: mutable lifecycle projection and approval reference;
- `eos_ea_document_revision`: immutable document content revisions.

PostgreSQL triggers reject revision UPDATE/DELETE and aggregate identity
mutation/deletion. The existing catalog, legal entity, and approval-case
identities are referenced rather than duplicated.

## Corrective Findings

- The initial implementation checked ACTIVE catalog state before replay lookup.
  It was corrected so an exact replay remains valid after catalog retirement.
- Revision admission now rejects company or owner identity drift in addition to
  definition drift.
- The historical W30 entry test incorrectly treated the frozen S0-01 source
  manifest as the current migration head. It now verifies that the frozen head
  remains a valid forward-only ancestor; each current Slice owns its exact head
  assertion.

## Verification

- W80-CA00J.1-.3 focused regression: `71 passed`, protected PostgreSQL test
  skipped when its explicit flag is absent.
- New document module focused coverage: `97%` with branch measurement enabled.
- Actual `nex_eos_test` protected smoke: `1 passed`.
  - asserted `nex_eos_test` / `nex_eos_user` identity;
  - applied and verified migration `2554`;
  - verified process reconstruction and exact replay;
  - verified append-only revision trigger rejection;
  - verified tenant-scoped zero residue. Test-only cleanup temporarily disables
    only the four immutable catalog/document triggers inside one transaction;
    no product deletion API was added.
- Repository Checkpoint Gate: `23,698 passed`, `199 skipped`.
- Repository statement coverage: `98.09%` (`95.00%` threshold).
- Repository branch coverage: `96.49%` (`94.00%` threshold).
- Contract validation: passed (`280` schemas, `322` examples, `260` negative
  examples, `10` OpenAPI documents).
- Golden-journey transition audit: passed.
- Demo/product dependency audit: passed.

## Handoff

W80-CA00J.4 may expose this persistence boundary through protected EOS APIs,
the AE facade, and the authenticated traditional document-entry UI. It must
reuse the catalog and document repositories and must not collapse
non-financial documents into `BusinessProposal`.
