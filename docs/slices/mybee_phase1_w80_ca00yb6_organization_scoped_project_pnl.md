# W80-CA00Y-B.6 Organization-Scoped Project P&L LIST/GET

## Status

- Completed: `2026-12-20`
- Parent: `W80-CA00Y-B`
- Result: `IMPLEMENTED_VERIFIED`
- Canonical operations: `FINANCE.PROJECT_PNL.LIST`,
  `FINANCE.PROJECT_PNL.GET`

## Implemented Boundary

Organization-scoped Project P&L reads now converge on the existing temporal
P&L API. A request that carries `organization_scope` uses the Stage-B
organization Project authority component; a self-scoped request continues to
use the existing temporal owner path unchanged.

The implementation deliberately adds no second P&L calculator, projection
table, worker, queue, or durable grant. It reuses:

- the Stage-A organization roster and leadership receipt;
- the Stage-B Project membership/lifecycle temporal join;
- `SqlAlchemyEosTemporalProjectPnlRepository` and existing P&L projections;
- `EosProjectPnlPrivacyGuard`, including payroll privacy and difference-attack
  controls; and
- the shared organization-resource HMAC cursor.

For every accounting period, EOS resolves the admitted organization-derived
Project set with fresh `project:pnl:read` authority. The result is then checked
for current projection freshness and privacy. An unauthorized Project is
omitted before any P&L projection is emitted; a privacy failure denies the
whole query so partial result shape cannot disclose a confidential Project.

## Product Contracts

- The browser, IA, and NSL may provide only the public organization selector.
- Trusted subject, organization, Project, receipt, and authority identities are
  resolved server-side.
- Cursor replay is bound to the normalized period, organization scope,
  operation, authority revision, and prior Project boundary.
- Authority drift, stale projection, invalid Project scope, or privacy denial
  fails closed.
- LIST and GET expose safe business projections and watermarks, never internal
  Project UUIDs, roster content, or raw privacy evidence.

## Verification

Focused formatting, lint, compilation, and regression:

- `ruff format --check`: PASS
- `ruff check`: PASS
- organization Project/P&L/proposal/Voucher and existing temporal P&L suite:
  `110 passed`
- focused organization P&L and Project suite: `25 passed`
- focused coverage: organization Project owner `93%`, organization P&L `99%`

Protected PostgreSQL checkpoint:

- `nex_eos_user@nex_eos_test`: migration head and temporal Project candidate
  query PASS
- `nex_oa_user@nex_oa_test`: historical Project authorization, current-scope
  revocation, restart, and zero-residue PASS
- EOS append-only organization history migration and trigger PASS

No remote model provider was required for this Slice.
