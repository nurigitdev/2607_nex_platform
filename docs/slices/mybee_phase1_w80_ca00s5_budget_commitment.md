# W80-CA00S.5 Commitment and Concurrent Availability Control

## Status

- State: CLOSED
- Date: 2026-12-11
- EOS migration head: `2569_eos_budget_commitment`
- Remote provider: not required
- Next Slice: `W80-CA00S.6`

## Product Boundary

This Slice adds one authoritative Budget commitment aggregate on top of the
approved Budget Book, Budget, Project binding, Project, Account, OA, EOS
business transaction, and outbox boundaries established by `.1` through `.4`.
It does not add another queue or scenario-specific execution path.

The protected operations are:

- `FINANCE.BUDGET_COMMITMENT.RESERVE`;
- `FINANCE.BUDGET_COMMITMENT.COMMIT`;
- `FINANCE.BUDGET_COMMITMENT.CONSUME`;
- `FINANCE.BUDGET_COMMITMENT.RELEASE`;
- `FINANCE.BUDGET_COMMITMENT.EXPIRE`; and
- `FINANCE.BUDGET_COMMITMENT.GET`.

Reservation resolves exact and current Book, Budget, and Project-binding
revisions. The Book version is stored separately from the Budget version.
Project, Account, currency, annual Mother/child partition, source identity,
and fresh `finance:budget:control` authority must all agree.

`CHILD_ONLY` rejects Mother direct commitments. `MOTHER_AND_CHILD` admits them
only through an explicit Mother binding. No implicit allocation or fallback is
created.

## Concurrency and Lifecycle

Migration `2569_eos_budget_commitment` adds the owner-scoped
`eos_budget_commitment` table. Its identity and authority lineage are
immutable; only the following transitions are admitted:

- `RESERVED -> COMMITTED | RELEASED | EXPIRED`;
- `COMMITTED -> COMMITTED | CONSUMED | RELEASED`.

Partial consumption remains `COMMITTED`; full consumption becomes
`CONSUMED`. Release returns only unused authority, while consumed authority
continues to count against the approved Budget. Expiry is explicit and cannot
occur before its timestamp.

The exact Budget and binding authority rows are locked before current usage is
summed. This serializes competing reservations on the canonical control key and
prevents both Account-budget and Project-binding overspend. Exact operation
replay returns the original result; changed semantics, stale versions, reused
sources, and cross-authority drift fail closed.

## PostgreSQL Evidence

The protected smoke applied the complete EOS migration inventory to an
isolated schema in `nex_eos_test` using `nex_eos_user`. Two concurrent
reservations of `700.0000` competed for the same `1000.0000` Budget and binding.
Exactly one returned `CREATED`; the other returned typed `409`. The isolated
schema was dropped and verified absent.

## Verification

- focused commitment unit/API tests: `14 passed`;
- focused commitment statement/branch coverage: `100% / 100%`;
- actual EOS PostgreSQL concurrency smoke: `1 passed`;
- EOS Slice Gate: `3,012 passed`, `83 skipped`;
- statement coverage: `96.77%`, above `.4` baseline `96.72%`;
- branch coverage: `94.82%`, above `.4` baseline `94.74%`;
- contract validation: PASS (`284` schemas, `324` examples, `261` negative
  examples, `10` OpenAPI documents);
- Golden Journey transition audit: PASS;
- product dependency audit: PASS;
- Ruff and `git diff --check`: PASS;
- coverage evidence: `reports/quality/w80-ca00s5-eos-slice-gate.json`.

## Decision

W80-CA00S.5 is CLOSED. `.6` may consume this commitment authority from the
Voucher and immutable Journal posting path and project actuals without using a
Budget projection as write authority.
