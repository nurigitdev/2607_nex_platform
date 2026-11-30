# W80-CA00J.6 PostgreSQL, Playwright, and Repository Protected Closure

## Status

CLOSED / EXACT-HEAD PROTECTED ACCEPTANCE PASSED

## Closed Boundary

- EOS owns electronic-approval document authority and terminal status.
- WC approval or rejection finalization updates the matching non-financial
  document atomically without fabricating an `ApprovedDocumentEnvelope` or
  monetary evidence.
- Each catalog definition's admitted OA action is preserved through submit and
  finalization; the accounting default remains compatible with existing
  amount-bearing journeys.
- Rejection reasons are retained by EOS and projected through AE to the owner
  Web view.
- IA-assisted and menu-driven creation converge on the same EOS DRAFT command,
  while explicit owner review and submission remain mandatory.
- No database migration, queue, or approval engine was added in this Slice.

## Protected PostgreSQL Evidence

The actual AE, EOS, WC, and OA test databases were migrated and used together.
The protected smoke covered approval, rejection, replay, restart recovery,
authority mismatch, missing authority, repository unavailability, and
zero-residue cleanup.

- Result: `1 passed, 71 deselected`.
- Runtime: `10.31s`.
- Terminal approval and rejection were idempotent under exact replay.
- Cross-authority and unavailable-repository paths failed closed.
- Non-financial finalization did not create amount-bearing signoff evidence.

## Authenticated Playwright Evidence

The authenticated Web acceptance passed `12` checks and captured `6`
screenshots under `reports/mybee/w80-ca00j6-playwright/`:

1. `01-active-document-selector.png`
2. `02-owner-draft.png`
3. `03-approval-line.png`
4. `04-submitted-status.png`
5. `05-rejection-reason.png`
6. `06-five-currency-presentation.png`

The evidence proves the active selector, owner-scoped DRAFT, approval line,
submitted state, required rejection reason, and KRW/USD/JPY/CNY/VND
presentation. Inactive definitions remain unavailable for new draft creation.

An asynchronous list-refresh race was found during the smoke: selecting the
new DRAFT before the refreshed list completed could leave the view on the
previous document. The Web now awaits the authoritative refresh before
selecting the returned document identity.

## Slice and Repository Gates

- EOS Slice Gate: `2,550 passed`, `70 skipped`.
- EOS statement coverage: `96.46%`.
- EOS branch coverage: `94.33%`.
- Contract validation: `280` schemas, `322` examples, `260` negative
  examples, and `10` OpenAPI documents.
- Web Node regression: `411/411` passed.
- Web React regression: `40` files and `184` tests passed.
- Web typecheck and production build passed.
- Full Web acceptance: `6` journeys, `71` checks, `16` screenshots.
- Exact-head Repository Full Gate: exit code `0`.
- Parallel Full Gate phase: `1,885` tests in `3300.783s`.
- Repository statement coverage: `96.12%`.
- Repository branch coverage: `94.94%`.
- Product statement/branch coverage: `98.09%` / `96.50%`.
- Smoke/test-harness statement/branch coverage: `93.59%` / `91.64%`.

The first Full Gate run exposed one stale Web acceptance assertion that still
expected the retired local form `12,500 KRW`. The canonical shared formatter
correctly rendered `KRW 12,500`; the acceptance was aligned with that admitted
contract and the complete exact-head Full Gate was rerun successfully.

## Acceptance Matrix Reconciliation

| Requirement | Evidence |
| --- | --- |
| Amount proposal and Project application | Existing exact-head product regressions and Full Gate remain green |
| Non-financial approval and rejection | Actual EOS/WC/OA/AE PostgreSQL protected smoke |
| Inactive/retired catalog rejection | Catalog policy regressions plus inactive selector exclusion |
| IA/menu convergence | W80-CA00J.6A DGX evidence and shared EOS DRAFT command |
| Tenant/owner/privacy isolation | Protected repository and API regressions |
| Replay/restart/no duplicate mutation | Actual PostgreSQL smoke and EOS Slice Gate |
| Five-currency presentation | Authenticated Playwright screenshot and component evidence |
| Zero residue | Protected smoke cleanup assertion and Repository Full Gate |

## Handoff

W80-CA00J and its W80-CA00J.6A corrective amendment are closed. The 46-entry
catalog remains a versioned inventory: only admitted active definitions are
operational, and additional document-specific business workflows require their
own domain activation rather than catalog-only activation.
