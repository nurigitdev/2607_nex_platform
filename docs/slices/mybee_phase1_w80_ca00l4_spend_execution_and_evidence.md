# W80-CA00L.4 SpendExecution and Evidence Persistence

## Status

IMPLEMENTED / ACTUAL POSTGRESQL SMOKE PASSED / TWO-LANE CHECKPOINT PASSED

## Product Boundary

- `SpendExecution` is a separate Project-scoped economic event. Approval of a
  BusinessProposal authorizes spending but does not prove that money was spent.
- A spend execution references one APPROVED `ApprovedDocumentEnvelope`, uses
  the envelope currency, and reserves only the requested allowance under a row
  lock. Concurrent executions cannot over-consume the approved amount.
- Each execution stores one immutable owner scope, Project identity, proposal
  reference, semantic hash, and replay key. Project allocations must conserve
  the execution amount exactly.
- The first durable `RECORDED` transition issues the immutable
  `spend_execution_no`. `CANCELLED` releases reserved allowance without
  deleting history.
- Evidence bytes remain in owner-private object storage. EOS persists only the
  object reference, purpose, content hash, media type, size, and evidence
  lineage. AE admits the dedicated `EOS_SPEND_EXECUTION_EVIDENCE` purpose while
  retaining the existing voucher attachment purpose.
- Evidence rows and allocation rows are append-only. Execution identity and
  issued business number are protected from database-level mutation.

## Lifecycle

`DRAFT -> RECORDED -> EVIDENCE_READY -> VOUCHER_LINKED -> POSTED`

- `DRAFT`, `RECORDED`, and `EVIDENCE_READY` may transition to `CANCELLED`.
- Exact replay returns the same durable execution and never issues a second
  number or reserves allowance twice.
- Tenant, company, Project, proposal, amount, currency, evidence purpose, and
  object hash drift fail closed.

## Implementation

- Added migration `2557_eos_spend_execution_evidence.sql` with the short table
  names `eos_spend_execution`, `eos_spend_allocation`, and
  `eos_spend_evidence`.
- Added the SQLAlchemy repository and service lifecycle in
  `spend_executions.py` and signed internal API routes in
  `spend_execution_api.py`.
- Reused `EosBusinessNumberService`, the existing Project resolver, OA Project
  authorization, ApprovedDocument allowance, and AE private object gateway.
- Added `finance:spend-execution:record` to the default employee and Project
  owner/manager/member entitlement projections.
- Added canonical EOS OpenAPI operations for create, read, record, evidence,
  and cancel.
- Rebound the EOS OpenAPI digest through the existing source-backed tool
  admission, D04/D12 manifests, candidate bundle locks, product registry, and
  foundation receipt. Signed skill package identities were unchanged.

## Verification

- Focused lifecycle/API and rejection-branch tests: `36 passed`.
- Actual `nex_eos_test` PostgreSQL protected smoke: `1 passed`.
  - verified `nex_eos_test` / `nex_eos_user` identity;
  - applied migrations through `2557` in an isolated schema;
  - raced two `600 KRW` executions against a `1000 KRW` approval and admitted
    exactly one;
  - cancelled the winner, proved allowance release, and recorded the second
    execution with the next immutable serial;
  - persisted private-object evidence metadata and proved the append-only
    database trigger;
  - dropped the isolated schema and verified zero residue.
- NeX-EOS Slice Gate: `2603 passed`, `73 skipped`; statement `96.42%`, branch
  `94.27%`.
- NeX-AE Slice Gate: `7218 passed`, `57 skipped`; statement `96.36%`, branch
  `94.48%`.
- NeX-OA Slice Gate: `1268 passed`, `14 skipped`; statement `96.39%`, branch
  `94.64%`.
- Two-lane Checkpoint Gate: passed in `2053.374s` across `1777` test files.
  - owner lane concurrency was exactly `2`;
  - all nine owner lanes passed;
  - serial integration and serial repository lanes passed;
  - combined statement coverage was `98.07%` and branch coverage was `96.47%`.
- Contract validation, Golden Journey transition audit, demo/product dependency
  audit, AE coverage ownership, and source-backed release checks: passed.

W80-CA00L.5 may now bind the first durable VoucherCandidate to an immutable
voucher number and to the exact execution/evidence amount set. It must preserve
correction revisions without allowing a candidate to change its economic
execution lineage.
