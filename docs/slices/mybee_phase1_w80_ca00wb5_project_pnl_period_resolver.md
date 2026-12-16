# W80-CA00W-B.5: Project P&L Period Resolver And LIST/GET Hardening

## Status

- State: COMPLETE
- Parent: `W80-CA00W-B`
- Owner service: NeX-EOS
- Authority service: NeX-OA
- DB migration: none
- New process, worker, or queue: none

## Product Boundary

This Slice adds temporal Project P&L LIST/GET owner handlers without adding a
second accounting implementation. The handlers reuse the existing immutable
Project P&L projection, accounting-period, Stage A membership history, OA
historical decision, and payroll privacy structures.

1. The default P&L selector is the server-side company business year.
2. Temporal selectors resolve to canonical EOS AccountingPeriods before any
   P&L candidate is exposed.
3. LIST returns only the latest projection version for Project-period pairs
   authorized for the entire AccountingPeriod.
4. GET requires exactly one AccountingPeriod and preserves the existing exact
   projection-version compatibility signal.
5. Partial-period membership is omitted from LIST and reported as
   `PNL_PERIOD_NOT_FULLY_AUTHORIZED` for an exact GET.
6. OA revalidates current authority against Stage A point evidence. The
   requested status filter is applied to the OA-proven historical Project
   state.
7. The existing payroll privacy and difference-attack guard protects every
   admitted projection before public projection.
8. Stale projections fail with `PROJECT_PNL_PROJECTION_STALE`; READ never
   triggers reconciliation or another write.
9. Pagination uses an HMAC-protected cursor bound to Tenant, Company, subject,
   selector, authority revision, Project Code, and period start.
10. Public responses expose Project Code, period, watermarks, freshness, and
    post-privacy amounts without Project UUID or raw authority evidence.

## Implementation

- `services/nex-eos/nex_eos/project_pnl_temporal.py`
  - AccountingPeriod resolver, latest projection repository, full-period
    membership admission, OA batch decision, privacy, cursor, and result hash
- `services/nex-eos/nex_eos/project_pnl_temporal_api.py`
  - protected temporal LIST/GET service routes
- Stage A temporal repositories
  - batched point evidence and range evidence exposed to the P&L owner handler
- EOS dependency composition
  - existing database runtime, OA service token, temporal Project query, and
    P&L privacy repository reused
- canonical JSON Schema and EOS OpenAPI
  - versioned LIST request, GET v2 request, and owner-safe response
- canonical platform lock
  - EOS OpenAPI digest promoted to the exact current source

## Verification

- Focused temporal P&L tests: `29 passed`
- B.2-B.5, strict AE consumer, P&L, contract, and snapshot regression:
  `108 passed`
- Actual PostgreSQL protected smoke: `2 passed`
  - EOS identity: `nex_eos_test / nex_eos_user`
  - OA identity: `nex_oa_test / nex_oa_user`
  - Stage A history/revocation/restart and zero residue: PASS
  - P&L projection/privacy query and zero residue: PASS
- EOS Slice Gate:
  - `3345 passed, 90 skipped`
  - statement coverage: `96.50%`
  - branch coverage: `94.08%`
  - contract validation: PASS (`295` schemas, `325` examples,
    `262` negative examples, `10` OpenAPI documents)
  - Golden Journey transition audit: PASS
  - product dependency audit: PASS
- `ruff`, `git diff --check`, EOS app startup, OpenAPI/schema parsing, and
  canonical platform-lock validation: PASS

## Coverage Note

The EOS branch result remains above the unchanged `94.00%` Slice floor and is
effectively unchanged from the B.4 `94.09%` baseline. The new temporal P&L
module has focused denial, stale, privacy, cursor, status, and partial-period
coverage; no threshold or exclusion was relaxed.

## Next Boundary

`W80-CA00W-B.6` may recover and compile the four Project/P&L READ sources,
freeze temporal schemas and semantic hashes, and sign D12/D04 artifacts. It
must not change the admitted NSL wheel or introduce runtime authority logic.
