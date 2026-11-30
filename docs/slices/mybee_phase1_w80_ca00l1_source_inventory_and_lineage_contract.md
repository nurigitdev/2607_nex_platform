# W80-CA00L.1 Source Inventory and Canonical Lineage Contract

## Status

IMPLEMENTED / NEX-EOS SLICE GATE PASSED

## Product Boundary

- Frozen the canonical new-write lineage as Project, BusinessProposal,
  business approval, ApprovedDocumentEnvelope, SpendExecution, evidence,
  VoucherCandidate, accounting approval, PostedJournal, and Project P&L.
- Preserved the existing direct approved-document-to-VoucherCandidate path as
  read/replay-only legacy compatibility. It is not the admitted complete write
  path for new expenses.
- Confirmed EOS as the Project, proposal, allowance, execution, voucher,
  Journal, and P&L authority; WC/EOS as approval authority; and private object
  storage plus EOS metadata as evidence authority.
- Identified SpendExecution and its evidence binding as the only current
  canonical-lineage implementation gaps. Existing aggregates are reused.
- Added no database table, API route, or remote-provider dependency.

## Implementation

- Added `expense_lineage_contract.py` with an immutable stage inventory,
  source ownership, fact semantics, activation gaps, canonical/legacy paths,
  fail-closed validation, and deterministic contract digest.
- Exported the contract through the public `nex_eos` package surface.
- Extracted the current Journal display identity into
  `build_legacy_journal_no()` without changing runtime behavior.
- Proved the current collision risk: the sequence key is
  `(tenant_id, company_id, period_id)`, while the display identity uses only
  tenant, fiscal year, and period-local sequence. Two periods in one fiscal
  year can therefore both project `VO00-2026-000001`, while Journal uniqueness
  spans tenant, company, and `journal_no`.
- Kept the legacy builder explicitly named and bounded for replacement by the
  W80-CA00L.2 admitted identifier profile.
- Changed parallel Checkpoint Gate admission to exactly two owner lanes. The
  shell wrapper and direct checkpoint CLI now default to two, and the wrapper
  rejects any other configured parallelism.

## Verification

- Focused lineage contract tests: `11 passed`.
- Lineage contract statement/branch coverage: `100% / 100%`.
- Posting and accounting focused regression: `161 passed`, `7 skipped`.
- Quality orchestrator and wrapper regression: `59 passed`.
- NeX-EOS Slice Gate: `2561 passed`, `70 skipped`.
- NeX-EOS statement coverage: `96.47%` (`95.00%` threshold).
- NeX-EOS branch coverage: `94.38%` (`94.00%` threshold).
- Contract validation: passed (`280` schemas, `322` examples, `260` negative
  examples, `10` OpenAPI documents).
- Golden-journey transition audit: passed.
- Demo/product dependency audit: passed.
- Python compilation and `git diff --check`: passed.

The Starlette/httpx deprecation warning remains the previously recorded
non-blocking backlog item. PostgreSQL, browser, and remote-provider smoke were
not required for this contract-only Slice.

W80-CA00L.2 may now select all four business-number profiles and implement the
atomic counter foundation. Its Checkpoint Gate must use exactly two parallel
owner lanes.
