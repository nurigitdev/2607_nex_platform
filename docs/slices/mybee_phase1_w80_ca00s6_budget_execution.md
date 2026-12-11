# W80-CA00S.6 Voucher, Journal, and Execution Projection Integration

## Status

- State: CLOSED
- Date: 2026-12-11
- EOS migration head: `2570_eos_budget_execution_projection`
- Remote provider: not required
- Next Slice: `W80-CA00S.7`

## Product Boundary

This Slice extends the existing VoucherCandidate to immutable PostedJournal
path. It does not add a second posting path, queue, or scenario-specific
runtime.

An active annual Budget Book makes the exact Budget commitment mandatory for
every Expense candidate line. Candidate submission revalidates the immutable
commitment against Company, Book revision, Project UUID and Project Code,
Account, currency, amount, and current `COMMITTED` state. Companies without an
active Budget Book retain the pre-existing Voucher behavior.

Journal posting consumes each admitted commitment inside the existing EOS
business transaction after the Journal is staged and before the candidate and
source document are settled. Commitment CAS loss or authority drift aborts the
whole transaction. Exact operation replay returns the original result and does
not add another consumption or projection actual.

## Persistence and Projection

Migration `2570_eos_budget_execution_projection`:

- adds nullable `budget_commitment_id` to the immutable candidate line;
- adds append-only `eos_budget_journal_consumption` lineage;
- adds rebuildable `eos_budget_execution_projection`; and
- protects consumption rows from update and delete.

Candidate semantic hashes include the commitment only when present, preserving
all legacy hashes. The projection is derived from approved Budget and binding
authority plus current commitments and immutable Journal consumption. It
provides non-duplicating `DIRECT`, `CHILDREN`, and `CONSOLIDATED` views and a
deterministic authority/watermark hash. The projection is never write
authority and can be rebuilt from authoritative state.

## PostgreSQL Evidence

The protected smoke applied the full EOS migration inventory to an isolated
schema in the actual `nex_eos_test` database as `nex_eos_user`. It created a
real Budget Book, Account Budget, Project binding, commitment, VoucherCandidate,
accounting approval evidence, and PostedJournal. Posting consumed the exact
commitment once, replay returned the same result, one immutable consumption row
remained, and the execution projection reported posted and available amounts.
The isolated schema was then dropped and verified absent.

## Verification

- focused Budget execution unit/API tests: `12 passed`;
- existing Voucher and Journal focused regression: `143 passed`, `7 skipped`;
- actual EOS PostgreSQL posting smoke: `1 passed`;
- EOS Slice Gate: `3,024 passed`, `84 skipped`;
- statement coverage: `96.78%`, above `.5` baseline `96.77%`;
- branch coverage: `94.83%`, above `.5` baseline `94.82%`;
- `budget_execution.py` and `budget_execution_api.py`: statement/branch
  `100% / 100%`;
- contract validation: PASS (`284` schemas, `324` examples, `261` negative
  examples, `10` OpenAPI documents);
- Golden Journey transition and product dependency audits: PASS;
- Ruff and `git diff --check`: PASS;
- coverage evidence: `reports/quality/w80-ca00s6-eos-slice-gate.json`.

## Decision

W80-CA00S.6 is CLOSED. `.7` may expose this authoritative Budget lifecycle
through one AE facade and owner-scoped user experience. Browser state must not
become Budget authority.
