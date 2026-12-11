# W80-CA00S.4 Approval Finalizer and Approved Authority Activation

## Status

- State: CLOSED
- Date: 2026-12-11
- EOS migration head: `2568_eos_budget_request_revision` (no new migration)
- Remote provider: not required
- Checkpoint: actual EOS/WC/OA PostgreSQL PASS
- Next Slice: `W80-CA00S.5`

## Product Boundary

This Slice connects the immutable Budget request introduced by `.3` to the
existing generic BUSINESS_FORMAL approval, WC projection, fresh OA authority,
EOS business transaction, immutable Budget, and Project Budget binding
boundaries. It does not add a Budget-specific queue, approval engine, or direct
write bypass.

The product path now:

1. resolves one exact submitted request revision and active Budget Book;
2. creates or exactly replays a deterministic approval business operation and
   approval instance;
3. projects the active approval stage through the existing WC adapter;
4. persists the approval case on the Budget request aggregate;
5. verifies the final BUSINESS_FORMAL proof, fresh OA
   `finance:budget:approve` authority, and requester/approver SoD;
6. atomically appends approved Budget, selected Project binding, or Budget Book
   policy revisions; and
7. marks the exact request revision approved in the same parent transaction.

`UNALLOCATED_POOL` activates Budget authority without inventing a Project
binding. `MOTHER_DIRECT` and selected `CHILD_PROJECT` lines create only their
explicit bindings. No implicit child fan-out is admitted.

## Authority and Replay

- The approval proof binds tenant, approval case, operation, payload hash,
  policy hash, protected operation reference, business operation, and exact
  request revision.
- Requester and final approver remain separate principals.
- OA authority is evaluated again at activation time; inactive or revoked
  authorization fails closed.
- The parent activation and every child Budget/binding write use deterministic
  operation IDs and semantic hashes.
- Exact replay returns the original activation result. Same identity with
  changed semantics conflicts.
- Transactionless activation is rejected rather than partially writing child
  authority.

## Capacity Correction

The existing Project Budget capacity guard previously considered bindings only
within the incoming Budget revision. It now resolves the latest revision of
each binding identity across all revisions of the same Budget and excludes the
binding currently being revised. This prevents both stale double counting and
capacity escape when a Budget revision changes without rebinding every child.

Tests cover reversed revision order, mixed amount/percentage modes, overflow,
stale revision, Project/Budget identity drift, and partial revision references.

## Checkpoint #1

The protected test created isolated schemas in:

| Owner | Database identity | Result |
| --- | --- | --- |
| EOS | `nex_eos_test / nex_eos_user` | PASS |
| WC | `nex_wc_test / nex_wc_user` | PASS |
| OA | `nex_oa_test / nex_oa_user` | PASS |

Each service's complete migration inventory was applied. The EOS path persisted
the generic approval instance and proof, activated one Budget and one selected
Project binding, exactly replayed both approval request and activation, denied a
cross-Tenant activation, and verified the request reached `APPROVED`. Every
isolated schema was dropped and verified absent after the run.

## Verification

- focused Budget approval/request/transaction/Budget regression: `116 passed`;
- focused `.4` approval tests: `20 passed`;
- actual EOS/WC/OA PostgreSQL Checkpoint: `1 passed`;
- approval API coverage: statement/branch `100%`;
- approval finalizer coverage: statement/branch `100%`;
- EOS Slice Gate: `2,998 passed`, `82 skipped`;
- statement coverage: `96.72%`, above `.3` baseline `96.71%`;
- branch coverage: `94.74%`, above `.3` baseline `94.72%`;
- contract validation: PASS (`284` schemas, `324` examples, `261` negative
  examples, `10` OpenAPI documents);
- Golden Journey transition audit: PASS;
- product dependency audit: PASS;
- Ruff and `git diff --check`: PASS;
- coverage evidence: `reports/quality/w80-ca00s4-eos-slice-gate.json`.

The first Gate run exposed both insufficient fail-closed branch coverage and an
unquoted OpenAPI flow-scalar description. Tests were expanded around denial,
stale/replay, transaction, and capacity branches, and the OpenAPI descriptions
were corrected before closure.

## Decision

W80-CA00S.4 is CLOSED. W80-CA00S.5 may add reservation, commitment, release,
expiry, and concurrent availability control on top of this approved authority
without changing approval ownership or introducing another queue.
