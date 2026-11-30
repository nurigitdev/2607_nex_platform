# W80-CA00L.7 Project Expense Lineage and User Projection

**Status:** COMPLETE

**Completed:** 2026-11-30
**Parent:** W80-CA00L

## Scope

This Slice exposes the W80-CA00L expense lineage through an owner-scoped EOS
read model, an AE browser facade, and the Project screen. It separates
operational approval/execution values from immutable accounting actuals and
uses Project Code plus business numbers as the normal user identity.

## Decisions

- Project Code is the external lookup key. UUIDs remain internal foreign keys
  and are rejected if they appear anywhere in the AE response projection.
- The read model separates approved amount, available approval,
  executed-unposted amount, posted direct actual, allocated actual, and
  unallocated actual instead of collapsing them into one misleading total.
- Project-set approvals remain shared authority and are counted separately;
  their full amount is not multiplied into every participating Project.
- The business-number chain is
  `proposal_no -> spend_execution_no -> voucher_no -> journal_no`.
- EOS derives the Project, active LegalEntity binding, operational values, and
  immutable P&L actuals from authoritative repositories under a fresh
  `project:pnl:read` authorization decision.
- Optional fiscal period and exact business-number filters are fail-closed.
- No database migration was required. Existing Proposal, SpendExecution,
  VoucherCandidate, PostedJournal, and Project P&L structures are reused.

## Implementation

- Added `eos_project_expense_query.v1` and the protected EOS route
  `GET /internal/v2/finance/projects/by-code/{project_code}/expense-lineage`.
- Added the AE owner-scoped route
  `GET /api/v1/projects/{project_code}/expense-lineage` with strict upstream
  validation, no-store response policy, and UUID-residue rejection.
- Added the Project-screen status action, business-number search,
  operational/accounting measures, and the four-number lineage table.
- Rebound the additive EOS OpenAPI digest through the existing Tool admission,
  D04/D12 Skill-Pack manifests, candidate bundle set, registry release, and
  W70 foundation receipt using the repository's deterministic builders.

## Verification

- Focused EOS query and rejection tests: `17 passed`; new EOS modules reached
  `100%` statement and branch coverage.
- Actual `nex_eos_test` PostgreSQL protected smoke: `1 passed`.
  - migrations were admitted in an isolated schema;
  - strict Posting produced the complete four-number lineage;
  - owner-scoped query and exact business-number search were verified;
  - the isolated schema was removed after the run.
- EOS Slice Gate: `2667 passed, 76 skipped`.
  - statement coverage: `96.44%` against the `96.41%` baseline;
  - branch coverage: `94.33%` against the `94.28%` baseline.
- AE Slice Gate: `7231 passed, 57 skipped`.
  - statement coverage: `96.38%` against the `96.36%` baseline;
  - branch coverage: `94.52%` against the `94.48%` baseline;
  - AE product coverage: statement `96.95%`, branch `94.79%`.
- W70 immutable admission and release-chain regression: `113 passed`.
- AE facade focused coverage: statement `99%`, branch `100%`.
- Web TypeScript typecheck passed; focused React tests: `7 passed`.
- Contract validation passed with `281` schemas, `322` examples,
  `260` negative examples, and `10` OpenAPI documents.

## Checkpoint

No Checkpoint Gate is repeated in this Slice. The parent W80-CA00L Checkpoint
after `.4` passed with exactly two lanes. Any subsequent Checkpoint execution
must continue to use exactly two lanes.

## Handoff

W80-CA00L.8 may now run the protected cross-service closure, authenticated
Playwright evidence, replay/restart and zero-residue checks, then the admitted
two-lane Repository Full Gate and final As-Built update.
