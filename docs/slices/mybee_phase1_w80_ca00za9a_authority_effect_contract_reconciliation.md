# W80-CA00Z-A.9A Authority And Effect-Delivery Contract Reconciliation

## Status

- Date: `2026-12-23`
- Status: `CLOSED_CONTRACT_ONLY`
- Runtime implementation/activation: `NOT_CLAIMED`
- Parent `W80-CA00Z-A.9`: still open
- Stage-B entry: `BLOCK`

## Decisions

The active amendment is
[`Installed Authority And Effect-Delivery Contract Reconciliation v1.0`](../transition/MyBee_Phase1/NeX_MyBee_W80_CA00Z_A_9A_Installed_Authority_and_Effect_Delivery_Contract_Reconciliation_v1.0.md).

1. Retain WC approval outbox -> existing delivery worker -> AE relay -> EOS
   signoff. EOS is the terminal HR effect authority; WC does not interpret HR
   business payload or run a new HR delivery process.
2. Reuse `SqlAlchemyEosBusinessTransactionCoordinator.execute_in_session()`
   for a deterministic child operation and outbox in the same terminal document
   transaction. Never attach a second outbox to the original submission
   operation: its existing replay resolver expects one event.
3. Add an explicit HR route to the existing EOS publisher in implementation;
   ACK only after atomic HR receipt/effect commit. Retain AE/OA routes, replay,
   rollback, poison-event visibility and ACK-loss safety.
4. Resolve authority through fresh OA and authenticated restricted EOS APIs.
   Receipt hashes and base64 operator contexts are not signed grants. Verify
   employee subject/profile/company mapping rather than inventing prefix rules.
5. Separate present authorization from historical observation and approved
   facts, as well as receipt freshness from stable replay semantics. A former
   leader gains no present access; later approver revocation does not rewrite
   an already authorized immutable approval fact.
6. Reuse existing owner tables, no new process/queue/table. Future additive
   migrations require storage-fit justification; A.9A itself performs no DB,
   runtime, OpenAPI, service-grant or deployment mutation.

The contract also fixes company-safe team review, effective-period roster
completeness, ordinary-leave versus entitlement authority, atomic conservation,
compatibility isolation, current OA role provisioning and the next implementation
Slices `.9B` through `.9F` before resuming the original `.9` acceptance.

## Evidence

- Versioned machine contract:
  `deployment/audits/mybee-w80-ca00za9a-authority-effect-contract.v1.json`
- Audit:
  `scripts/quality/run_mybee_w80_ca00za9a_contract_audit.py`
- Contract tests:
  `tests/test_platform_mybee_w80_ca00za9a_contract_reconciliation.py`
- Generated report:
  `reports/mybee/w80-ca00za9a/source-contract.json`

The audit checks seventeen source AST bindings, table columns, ownership,
topology, authority/replay/ACK invariants, existing operation IDs, proposed API
status, unchanged Gate boundary and follow-up order. It uses the existing
`nex_runtime.semantic_hashes` helper for traceability and does not add a local
hash implementation or an authorization token scheme.

Contract/audit verification is not actual PostgreSQL, live provider, Compose,
container restart, Playwright or Repository Full Gate evidence. Those gates
remain with the parent; A.9 HR coverage is still `84.14%` statement / `65.38%`
branch and its unchanged thresholds remain unmet.

## Verification Results

- Source audit: PASS, seventeen bindings, zero contract issues.
- New contract tests: `24 passed`.
- Combined HR/facade/owner/Gate focused regression: `158 passed`.
- Existing EOS/WC reuse-point regression: `188 passed, 1 skipped`. The skipped
  test is the disabled opt-in W80-CA00J.6 AE/EOS/WC/OA PostgreSQL smoke, not a
  successful installed receipt.
- Ruff for the new script/tests and `git diff --check`: PASS.
- No DB, application runtime, OpenAPI, service-grant or deployment mutation.
- No DGX, Compose, Playwright or Repository Full Gate execution in A.9A.

Test counts describe separate, potentially overlapping runs; they are not a
distinct aggregate total. Existing Starlette/httpx and SQLite datetime adapter
deprecation warnings remain non-blocking.

Reports are under `reports/mybee/w80-ca00za9a/`: `source-contract.json`,
`contract-tests.xml`, `focused-regression.xml`, and
`reused-mechanics-regression.xml`.
