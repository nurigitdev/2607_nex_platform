# W80-CA00Y-B.2 Organization Scope Selector

## Status

- Slice: `W80-CA00Y-B.2`
- Status: `IMPLEMENTED_VERIFIED`
- Owners: `nex-eos` organization history and current leadership authority
- Remote provider required: no

## Product Boundary

- `CURRENT` and `AS_OF` reuse the Stage-A point observation contract.
- `DURING` reconstructs the organization graph and roster only at immutable
  organization or membership event boundaries. It does not poll daily
  snapshots or create a second history model.
- The interval resolver clips half-open membership intervals to the requested
  period and binds every interval to the organization graph digest that proved
  it.
- The scope service collects bounded roster pages, replays every collected page
  before issuance to detect history or cursor drift, and requires one stable
  OA authority revision, leadership assignment, root organization, and query
  digest across the page set.
- The aggregate receipt is short-lived, read-only, non-bearer, and binds the
  selector, page receipt/evidence hashes, ordered roster digest, current OA
  authority hash, and current leadership assignment/version.
- `organization_hint` may select only among organizations currently led by the
  requester. Historical leadership never restores current access.
- `member_hint` is resolved through a trusted identity source and then
  intersected with the admitted roster. Internal subject IDs are not emitted in
  the safe clarification or aggregate receipt projection.
- Ambiguous member names return safe employee-number/name candidates. Missing,
  cross-scope, expired, revoked, drifted, or over-broad requests fail closed.
- No database migration, queue, process, or business state mutation was added.

## Implementation

- `organization_history.py`
  - event-boundary interval observation and deterministic opaque cursor;
  - graph reconstruction, ancestry proof, interval merge, completeness guard.
- `organization_historical_authorization.py`
  - interval receipt issuance and consumption;
  - exact current-led organization selection and receipt-time leadership
    revalidation.
- `organization_scope.py`
  - typed selector normalization;
  - bounded page aggregation and drift recheck;
  - identity-candidate intersection;
  - aggregate receipt issue/consume boundary.

## Verification

- Ruff focused check: pass.
- Stage-A/B focused tests: `27 passed` (`18` B.2 plus `9` Stage-A resolver and
  dual-time authorization tests).
- EOS Slice Gate: pass.
  - `3430 passed, 92 skipped`
  - statement coverage: `96.57%`
  - branch coverage: `93.94%`
  - owned `organization_scope.py`: statement `94.62%`, branch `87.50%`
- Contract validation, Golden Journey transition audit, and
  demo-to-product dependency audit: pass.
- Evidence: `reports/quality/w80-ca00yb2-organization-scope.json`.

## Checkpoint Decision

The authority/selector checkpoint is admitted. `.3` may consume only the
trusted `authorized_subjects` result and aggregate receipt from this boundary;
browser, model, and NSL inputs must not supply trusted subject IDs or roster
rows.
