# W80-CA00Y-A.4 Backfill And Completeness

## Status

- Slice: `W80-CA00Y-A.4`
- Status: `IMPLEMENTED_VERIFIED`
- Owner: `nex-eos`
- Database migration: none; reuses the typed history schema

## Product Boundary

- Existing current organization rows receive one deterministic baseline for
  their current source version.
- The baseline begins at the current row's `updated_at`, not its historical
  `effective_from`, because earlier in-place changes cannot be reconstructed.
- Such baselines are marked `BACKFILL / PARTIAL_PRE_FOUNDATION`.
- Live `COMPLETE` events are never replaced or reclassified by backfill.
- Re-running backfill reports replayed rows and writes no duplicate events.
- The report freezes per-aggregate scanned, inserted, and replayed counts,
  earliest proven instant, and a semantic report hash.

## Operations

`scripts/deployment/backfill_eos_organization_history.py` requires migration
`2579_eos_organization_history`, records the admitted database identity, and
supports an optional Tenant scope. It neither runs migrations nor mutates the
current projection.

## Verification

- Legacy versioned rows are classified partial from their last update only.
- Unit, membership, and leadership baselines are deterministic and replay-safe.
- Existing live history remains `LIVE / COMPLETE`.
- Remote model providers are not used by this Slice.
