# W80-CA00Y-A.3 Atomic History Writer Integration

## Status

- Slice: `W80-CA00Y-A.3`
- Status: `IMPLEMENTED_VERIFIED`
- Owner: `nex-eos`
- Database migration: none; reuses `2579_eos_organization_history`

## Changes

- Organization unit create/revise, organization membership assign/transition,
  and leadership assignment assign/transition now append typed history in the
  same EOS unit of work as the current projection mutation.
- The physical create path inserts the current row before history only to
  satisfy the history foreign key. Both writes are one transaction and a
  history failure rolls the current row back.
- API actor identity is derived exclusively from the admitted federated
  operator context. Browser payload actor fields are ignored.
- Correlation and causation identity continue from trusted request headers.
  Internal provisioning callers retain explicit system actor defaults.
- End transitions close the effective interval. Reactivation opens a new
  interval and increments the source version.
- No-change revision or lifecycle transition fails closed without creating a
  synthetic source version.

## Verification

- Focused unit and API regression covers create, revise, end, reactivate,
  server-derived actor, request lineage, no-change rejection, and atomic
  rollback.
- Existing P8-S10 and W80-CA00M organization regressions remain admitted.
- Remote model providers are not used by this Slice.
