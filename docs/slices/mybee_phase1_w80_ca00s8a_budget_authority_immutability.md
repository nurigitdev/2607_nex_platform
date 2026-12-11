# W80-CA00S.8A Approved Budget Authority Database Immutability Hardening

Status: **CLOSED**
Closed: 2026-12-11

## Decision

Approved Budget authority is append-only at both the product service and
PostgreSQL boundaries. Changes create a new version; they never update or
delete an admitted historical version.

The database-enforced boundary covers:

- `eos_budget_book`;
- `eos_budget`;
- `eos_project_budget_binding`.

VoucherCandidate and PostedJournal contracts are unchanged. The migration adds
no table, queue, API field, or remote-provider dependency.

## Implementation

Migration `2571_eos_budget_authority_immutability` installs one shared trigger
function and three table-specific `BEFORE UPDATE OR DELETE` triggers. Each
mutation fails with PostgreSQL SQLSTATE `55000`. INSERT remains admitted so the
existing service repositories can append the next Book, Budget, or binding
version.

The canonical Budget contract now freezes
`mutation_policy=INSERT_NEW_REVISION_ONLY`. The active W80-CA00S release set is
promoted to:

`sha256:5d37675d7e2ba37d592689ff2547604a189e663f5b5e5ea1aa75b7cda2d4a603`

## Verification

- Source and contract regression: 107 passed, 1 protected skip.
- Actual isolated-schema compatibility smoke: 5 passed across EOS, WC, and OA
  test databases.
- The compatibility matrix covered approval activation, concurrent commitment,
  Journal consumption, and authority immutability under migration head `2571`.
- The smoke attempted UPDATE and DELETE against all three authority tables;
  all six mutations were rejected and all source rows remained present.
- EOS Slice Gate: 3,025 passed, 85 skipped.
- EOS statement coverage: 96.78% (threshold 95.00%).
- EOS branch coverage: 94.83% (threshold 94.00%).
- Contract validation: 284 schemas, 324 examples, 261 negative examples, and
  10 OpenAPI documents.
- Golden journey transition and product dependency audits passed.

The protected PostgreSQL schema was dropped after verification. No persistent
test residue or secret was added.
