# W80-CA00W-B.4: Temporal Project LIST/GET Owner Handlers

## Status

- State: COMPLETE
- Parent: `W80-CA00W-B`
- Owner service: NeX-EOS
- Consumer: NeX-AE API
- DB migration: none
- New process, worker, or queue: none

## Product Boundary

This Slice makes the temporal Project candidate resolver and bounded OA
historical authorization batch converge on one EOS-owned LIST/GET handler.
The current `/api/v1/projects` compatibility route remains available, while
the new temporal routes are the canonical historical-read boundary.

1. EOS resolves Project membership and lifecycle candidates before authority.
2. EOS chooses a deterministic point inside the requested membership and
   lifecycle overlap and submits at most 100 candidates to the OA batch route.
3. OA decides fresh current scope and historical evidence independently per
   Project.
4. Denied Projects are omitted without leaking identity or denied counts.
5. The public projection uses Project Code and never emits internal Project
   UUIDs or raw authorization evidence.
6. Pagination cursors are signed, filter-bound, and bound to the OA authority
   revision so revocation invalidates continuation.
7. AE is a strict HTTP consumer and exposes the same owner result without WC,
   cross-service database reads, or duplicated business filtering.
8. LIST and GET never trigger P&L refresh or any other write-side effect.

## Implementation

- `services/nex-eos/nex_eos/project_temporal_owner.py`
  - EOS owner service and OA batch client
  - point-evidence selection, bounded admission, omission, and cursor binding
- `services/nex-eos/nex_eos/project_temporal_api.py`
  - protected `projects:temporal-list` and `projects:temporal-get` routes
- `services/nex-eos/nex_eos/project_temporal_query.py`
  - point evidence and cursor inspection support
- `services/nex-ae-api/nex_ae_api/project_temporal_read.py`
  - strict owner-service consumer and user API projection
- EOS/AE application composition
  - existing processes and service-token boundary reused

## Contract And Baseline Reconciliation

- The OA OpenAPI digest in `domains/mybee/compatibility/platform.lock.json`
  was promoted to the canonical batch-enabled OpenAPI source from B.3.
- The deployment coupling audit now inventories the additional AE-to-EOS
  temporal consumer default in `nex_ae_api/main.py` (`67` occurrences in `41`
  files). No new process or forbidden direct database/provider coupling was
  introduced.
- Two previously changed repository tests had stale semantic digests in the
  explicit ownership manifest. Their reviewed execution classes and risk
  signals were unchanged; only source digests were reconciled.

## Verification

- Focused EOS owner/API tests: `7 passed`
- Focused AE strict-consumer/API tests: `3 passed`
- W80-CA00W-B.2 regression: `17 passed`
- W80-CA00W-B.3 regression: `18 passed`
- Existing AE Project facade regression: `22 passed`
- Representative EOS regression: `34 passed`
- Actual EOS PostgreSQL protected smoke:
  - identity: `nex_eos_test / nex_eos_user`
  - migration head: `2577`
  - temporal resolver and zero-residue result: PASS
- Actual OA PostgreSQL protected smoke:
  - identity: `nex_oa_test / nex_oa_user`
  - migration head: `2560`
  - replay, revocation, restart, and zero-residue result: PASS
- AE Slice Gate:
  - `7946 passed, 58 skipped`
  - statement coverage: `96.34%`
  - branch coverage: `94.24%`
- EOS Slice Gate:
  - `3316 passed, 90 skipped`
  - statement coverage: `96.53%`
  - branch coverage: `94.09%`
- Canonical lock/coupling focused regression after reconciliation:
  - `17 passed`
- Full ownership inventory:
  - `2012` test files
  - `324` source-unowned, `78` source-multi-owned
  - missing/duplicate assignments: `0 / 0`
- Two-lane Checkpoint Gate r2:
  - status: PASS
  - test files: `1896`
  - duration: `2414.329s`
  - serial integration: `231` files / PASS
  - repository concurrent: `64` files / PASS
  - repository protected: `19` files / PASS
  - combined statement coverage: `97.94%`
  - combined branch coverage: `96.12%`
  - contract, Golden Journey transition, and product-dependency audits: PASS

## Gate Notes

An EOS Gate first reported branch coverage at `93.96%`, just below the
`94.00%` floor. Route and network failure branches were covered and the
official serial rerun passed at `94.09%`. A concurrent diagnostic rerun was
discarded because two commands shared the default `.coverage` file; it is not
admitted evidence.

The first Checkpoint run passed all nine owner-service lanes but failed seven
serial snapshot tests because the B.3 OA OpenAPI digest and the B.4 loopback
inventory had not yet been promoted. The product contracts were retained, the
two canonical snapshots were reconciled, and all seven failures passed in the
focused rerun before Checkpoint r2.

## Next Boundary

`W80-CA00W-B.5` may add temporal Project P&L LIST/GET only after normalizing
accounting periods, requiring full-period historical membership authority, and
preserving privacy, watermark, and no-implicit-reconcile guarantees.
