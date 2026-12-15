# W80-CA00V.2 Canonical Owner-Service Handler and Facade Convergence Audit

**Status:** CLOSED

**Date:** 2026-12-15

## Result

The four active NSL capabilities all enter EOS through the existing protected
EOS API and resolve to exactly one EOS application-service handler. AE owns
input adaptation, service trust, orchestration, and result validation; it does
not own or duplicate the ERP mutation/query rule.

| Operation | Canonical EOS handler |
| --- | --- |
| `FINANCE.COST_ALLOCATION.RUN` | `EosCostAllocationService.run` |
| `FINANCE.PROJECT_PNL.RECONCILE` | `EosProjectPnlReconcileService.reconcile` |
| `FINANCE.VOUCHER.APPROVE_AND_POST` | `EosJournalPostingService.execute` |
| `PROJECT.WORK_CODE_SET.GET` | `EosProjectBusinessService.get_work_code_set` |

The executable binding contract is
`contracts/admissions/nex_eos/w80_ca00v_owner_handler_bindings.v1.json`.
`scripts/quality/run_mybee_w80_ca00v2_handler_convergence.py` checks the exact
activation set, OpenAPI method/path, AE transport path, EOS route function,
`app.state` dependency wiring, and handler class/method.

## Decisions

- Canonical owner-service handler ownership remains in EOS.
- AE business-rule ownership and owner-API bypass are prohibited.
- Existing menu/API projections that use a different operation identity are
  not misreported as equivalent to an active operation.
- No runtime selection, migration, process, worker, queue, daemon, image, or
  Compose topology changed.
- W80-CA00V.3 may add guards around API-only, WC-only, and topology boundaries.

## Verification

- focused convergence tests: `5 passed`;
- executable audit: `active=4`, `bindings=4`, `issues=0`;
- AE Slice Gate: `7792 passed`, `58 skipped`;
- statement coverage: `96.37%` (threshold `95.00%`);
- branch coverage: `94.29%` (threshold `94.00%`);
- contract, Golden Journey transition, demo/product dependency, and AE
  coverage-ownership audits: PASS.
