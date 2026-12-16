# W80-CA00W-B.3: OA Bounded Historical Decision Batch

## Status

- State: COMPLETE
- Parent: `W80-CA00W-B`
- Owner service: NeX-OA
- DB migration: none
- Public user projection: deferred to `W80-CA00W-B.4`

## Product Boundary

The existing Stage A `HISTORICAL_SELF` decision remains authoritative. This
Slice adds a server-only batch optimization and does not add a new authority
model, process, worker, queue, or persistence table.

1. A request contains one tenant, subject, action, temporal mode, minimum source
   version, and correlation identity.
2. The request contains between 1 and 100 independent Project evidence items.
3. Current effective authorization is resolved exactly once per batch.
4. Every item receives an independent hash-bound allow or denial receipt.
5. A future item or divergent historical evidence cannot weaken or authorize a
   different item.
6. Cross-tenant or cross-subject EOS evidence, duplicate decisions, malformed
   bindings, and unbounded requests are rejected before historical evidence
   resolution.
7. Current scope revocation affects all items immediately and changes the
   authority revision used by the downstream EOS cursor.
8. The endpoint requires signed service authority with `service:call` and
   `authorization:read`; responses are `no-store`.

## Implementation

- `services/nex-oa/nex_oa/project_historical_authorization.py`
  - maximum-100 batch admission
  - single current-authority resolution
  - independent evidence evaluation and receipts
  - deterministic batch receipt
  - protected internal route
- `contracts/openapi/nex-oa.openapi.yaml`
  - canonical batch route, service scopes, and bounded request contract

## Verification

- Focused Stage A and batch tests:
  - `49 passed, 1 protected test skipped`
- Actual OA PostgreSQL protected smoke:
  - database identity: `nex_oa_test / nex_oa_user`
  - migration head: `2560_oa_administrative_session_authority`
  - two Project entitlement snapshots, allow batch, stale source denial,
    current-scope revocation, scope restoration, service reconstruction, replay,
    and zero-residue schema removal
  - result: `1 passed`
- OA Slice Gate:
  - `1451 passed, 17 skipped`
  - statement coverage: `96.54%` (minimum `95.00%`)
  - branch coverage: `94.89%` (minimum `94.00%`)
  - contract validation: PASS (`292` schemas, `325` examples, `262` negative
    examples, `10` OpenAPI documents)
  - Golden Journey transition audit: PASS
  - demo/product dependency audit: PASS
- Static checks:
  - `ruff check`: PASS
  - `py_compile`: PASS

## Gate Finding Closed

The first OA Gate identified the new runtime route as absent from the canonical
OpenAPI inventory, increasing classified drift from 21 to 22. The route was
documented instead of relaxing the historical drift threshold. The affected
contract regressions and the complete OA Gate then passed with drift restored to
21.

## Next Boundary

`W80-CA00W-B.4` may expose only EOS candidate rows with an OA allow receipt. It
must strip internal Project UUIDs, preserve Project Code as the public identity,
bind pagination to the batch authority revision, and keep current menu/API and
Agent consumers on one canonical owner handler.
