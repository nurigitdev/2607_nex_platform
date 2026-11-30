# W80-CA00L.3 Project-Scoped Proposal Admission and Proposal Number

## Status

IMPLEMENTED / ACTUAL POSTGRESQL SMOKE PASSED / EOS SLICE GATE PASSED

## Product Boundary

- Installed EOS composition now admits new amount-bearing BusinessProposal
  writes only through the `PROJECT_SCOPED_NUMBERED` policy.
- Every admitted Project reference is verified as one UUID/code pair against an
  ACTIVE Project, ACTIVE LegalEntity, and effective APPROVED
  ProjectCompanyBinding in the same EOS transaction.
- Project UUID values remain internal authority keys. User-facing lookup and
  projections expose the immutable Project code and proposal number.
- The proposal number is issued atomically with the first immutable revision by
  the W80-CA00L.2 number service. A failed Project admission or failed proposal
  write rolls back the counter issue as well.
- Historical rows may retain `proposal_no = NULL`; prospective installed writes
  require a number. The explicit `LEGACY_COMPATIBILITY` repository profile is
  retained for historical replay and isolated fixtures, not installed product
  writes.
- Revision writes preserve the original proposal number and revalidate current
  Project/LegalEntity authority. Company-scoped amount-bearing proposal writes
  fail closed.

## Implementation

- Added nullable `proposal_no` persistence plus partial uniqueness, format
  validation, and a PostgreSQL immutability trigger in migration
  `2556_eos_business_proposal_number.sql`.
- Added strict and compatibility write-policy profiles to
  `SqlAlchemyEosBusinessProposalRepository`.
- Added paired Project identity canonicalization so sorting never disconnects a
  Project UUID from its Project code.
- Added owner-scoped proposal-number resolution through
  `BUSINESS.PROPOSAL.GET_BY_NUMBER` and the canonical EOS OpenAPI contract.
- Wired `EosBusinessNumberService` and the strict proposal repository into the
  installed EOS dependency composition.
- Reconciled the W80-CA00L.2 migration test to verify its own inventory entry
  rather than assuming migration `2555` remains the repository head forever.

## Verification

- Focused repository/API tests: `18 passed`.
- BusinessProposal and signoff regression: `157 passed`, `2 skipped` protected
  smoke cases.
- W80-CA00L.2/`.3` migration and numbering regression: `34 passed`.
- Actual `nex_eos_test` PostgreSQL protected smoke: `1 passed`.
  - verified `nex_eos_test` / `nex_eos_user` identity;
  - applied migration `2556` in an isolated schema;
  - admitted eight concurrent Project-scoped proposals with serials `000001`
    through `000008`;
  - proved exact replay does not advance the number ledger;
  - proved owner-scoped number lookup and database-level number immutability;
  - dropped the isolated schema and verified zero residue.
- NeX-EOS Slice Gate: `2596 passed`, `72 skipped`.
- NeX-EOS statement coverage: `96.48%` (`95.00%` threshold).
- NeX-EOS branch coverage: `94.36%` (`94.00%` threshold).
- Contract validation, Golden Journey transition audit, and demo/product
  dependency audit: passed.

W80-CA00L.4 may now introduce SpendExecution as a separate Project-scoped
economic event. It must reference an APPROVED BusinessProposal and consume its
approved allowance without turning proposal approval itself into evidence that
money has already been spent.
