# W80-CA00M.9C Tenant Access History Identity and Timestamp Presentation

**Status:** CLOSED

**Date:** 2026-12-02

## Boundary

The Tenant administration access-history projection now presents the user
account and display name without changing authentication event persistence or
adding a database migration. OA remains the identity and audit system of
record.

The projection resolves only subjects belonging to the requested Tenant. An
unmatched historical account retains its immutable `subject_ref.id` while its
display name remains unavailable. Events without a human subject remain valid
system events and are not assigned a synthetic user identity.

## Implementation

- OA enriches access events with `subject_identity.account_id` and
  `subject_identity.display_name` from the Tenant-scoped subject registry.
- PostgreSQL resolves the event subject set in one bounded query rather than
  issuing one query per event.
- AE Web displays separate `Account` and `Name` columns and preserves the
  nested `subject_ref.id` as the compatibility fallback.
- Access-history timestamps use the fixed Asia/Seoul presentation format
  `YYYY-MM-DD HH:mm:ss`.
- The installed administration Playwright journey now rejects missing identity
  columns and timestamps that do not match the presentation contract.

## Verification

- OA focused regression: `21 passed`
- actual OA test PostgreSQL protected smoke: `1 passed`, isolated schema removed
- OA Slice Gate: `1347 passed`, statement `96.52%`, branch `94.90%`
- AE Web component regression: `5 passed`
- AE Web TypeScript check: `PASS`
- AE Web Slice Gate: `297 passed`, statement `97.78%`, branch `97.28%`
- contract, Golden Journey transition, and demo/product dependency audits:
  `PASS`

Remote model providers were not required or contacted.
