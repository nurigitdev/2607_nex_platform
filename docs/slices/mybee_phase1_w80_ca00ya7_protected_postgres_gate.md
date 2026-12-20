# W80-CA00Y-A.7 Protected PostgreSQL Gate And Stage-B Entry

## Status

- Slice: `W80-CA00Y-A.7`
- Status: `IMPLEMENTED_VERIFIED`
- Owners: `nex-eos`, `nex-oa`
- Remote provider: not used
- Public Web, NSL, worker, process, or queue activation: none

## Closure

- Exact create replay now returns the existing current projection without a
  duplicate history event; changed replay conflicts with zero mutation.
- Optimistic current-projection UPDATE predicates include the expected source
  version, so one concurrent writer wins and the loser receives a typed
  version conflict.
- Migration `2580_eos_organization_history_writer_guard` adds deferred
  PostgreSQL guards. Organization unit, membership, and leadership assignment
  INSERT/UPDATE operations must commit with a matching immutable history row;
  projection DELETE remains prohibited.
- The historical roster resolver now provides deterministic opaque cursor
  pagination with a maximum page size of 100.
- Existing organization revision compatibility is retained: an admitted
  revision command with the expected version may create a new `REVISED`
  version even when the requested status already equals the current status.

## Protected Evidence

The actual EOS/OA PostgreSQL gate used isolated schemas and verified:

- latest EOS/OA migration admission and database identity;
- create replay, changed replay, rename/reparent, membership transfer, and
  leadership replacement;
- concurrent revision conflict and restart-safe deterministic resolution;
- current leader historical observation and former-leader denial;
- cross-Tenant denial, OA scope revocation, subject suspension, and receipt
  expiry;
- history UPDATE rejection and current-projection history-bypass rejection;
- backfill replay convergence, zero Project/proposal/Voucher/Journal/P&L
  mutation, and schema zero residue.

Focused results:

- Stage-A unit regression: `24 passed`
- Actual EOS/OA PostgreSQL protected gate: `1 passed`
- Migration/immutability and backfill PostgreSQL smoke: `2 passed`
- EOS Slice Gate: `3412 passed`, `92 skipped`; statement `96.62%`, branch
  `94.09%`; contract, Golden transition, and product-dependency audits passed
- OA Slice Gate: `1451 passed`, `18 skipped`; statement `96.54%`, branch
  `94.86%`; contract, Golden transition, and product-dependency audits passed

## Completeness And Stage-B Decision

`W80-CA00Y-B` is **ALLOWED** for organization-scoped Project, proposal,
Voucher, and P&L READ design and activation when it consumes the Stage-A
receipt and preserves current OA authorization, current EOS leadership, bounded
set-based owner queries, privacy, and cross-Tenant denial.

The following remain **BLOCKED**:

- inferring identity across organization split, merge, or replacement;
- treating a partial pre-foundation baseline as complete;
- using historical leadership as current authority;
- accepting browser/model-selected subject or organization identities;
- N+1 self queries, WC READ queues, or a second organization source of truth.

Split/merge has no admitted source event or successor/predecessor contract in
Stage A. A query requiring that inference must return
`HISTORICAL_ORG_LINEAGE_UNPROVEN` until a separate controlled amendment is
approved.
