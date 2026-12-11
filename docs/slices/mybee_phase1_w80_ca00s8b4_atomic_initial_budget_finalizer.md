# W80-CA00S.8B.4 Atomic Initial Budget Finalizer

Status: **CLOSED**
Closed: 2026-12-11

## Decision

An `ACCOUNT_DETAILED` Project application creates its Project and exact initial
Budget authority in the same EOS transaction that accepts the terminal
Project committee decision. The committee case remains the only human
approval case for the initial Budget.

Initial Budget authority and PA/D12 operational readiness are independent:

- `PROJECT_COMMITTEE_INITIAL` proves the finance-authorized committee decision
  that admitted the Project and its initial Budget;
- `D12_WORK_SET` continues to prove PA operational readiness for later
  Agent-controlled work; and
- neither authority can substitute for the other.

## Implementation

- Migration `2573_eos_initial_budget_authority_basis` adds an explicit
  authority basis to Project Budget bindings, backfills existing bindings as
  `D12_WORK_SET`, preserves the immutable trigger, and adds immutable Project
  application lineage to initial BudgetRequest revisions.
- `EosProjectInitialBudgetFinalizer` validates the exact application revision,
  Budget intent hash, composite approval hash, terminal stage decisions, fresh
  OA finance role/scope, and attachment manifest before creating authority.
- Mother Project approval creates the annual Budget Book, INITIAL
  BudgetRequest, Account Budget, and applicable Project binding atomically.
- Child Project approval locks the exact active Mother Budget Book and reuses
  its approved Account Budget. It creates only the Child binding and its
  immutable initial request lineage.
- A ROUGH Budget application activates only the Project and reports
  `BUDGET_DETAIL_REQUIRED`; it creates no spend authority.
- Existing later BudgetRequest approval and the Project initial finalizer now
  share `EosBudgetAuthorityMaterializer`. Budget Book, Account Budget, binding,
  replay identity, and capacity rules therefore have one implementation.
- Legacy D12-backed payload hashes remain unchanged. Committee authority is
  included only for the new authority variant.
- No second approval case, queue, worker, or scenario-specific table was
  introduced.

## Atomicity And Replay

- Project, Project/Company binding, INITIAL BudgetRequest, Budget Book,
  Account Budget, Project binding, lifecycle event, entitlement event,
  business operation, and outbox work share one EOS transaction.
- Injected finalizer failure rolls the transaction back without partial
  Project or Budget authority.
- Exact replay returns the existing result. Changed application, Budget,
  authority, or evidence semantics fail closed.
- Existing D12 BudgetRequest initialization remains independent and continues
  to create Account Budget authority through its original workflow.

## Verification

- Focused Budget and W80-CA00S.8B regression: 160 passed; one protected test
  was intentionally disabled in the local focused run.
- Actual PostgreSQL protected checkpoint:
  - EOS `nex_eos_test`: migration 2573 plus atomic Project/initial Budget
    finalization passed;
  - WC `nex_wc_test`: concurrent authority-role claim and restart projection
    passed; and
  - OA/EOS `nex_oa_test` and `nex_eos_test`: Project entitlement lifecycle,
    restart, and zero-residue verification passed.
- EOS Slice Gate: 3115 passed, 86 protected skips, statement coverage 96.79%,
  and branch coverage 94.88%.
- Branch coverage improved over the preceding 94.85% EOS baseline.
- `project_initial_budget_finalizer.py` reached 100% statement and branch
  coverage; `budget_authority_materializer.py` reached 100% branch coverage.
- Contract validation passed for 285 schemas, 324 examples, 261 negative
  examples, and 10 OpenAPI documents.
- Golden-journey transition and demo/product dependency audits passed.
- Remote model providers were not required.

## Handoff

W80-CA00S.8B.5 may now connect the AE/Web Project editor, approval projection,
ROUGH detail admission, readiness, and spend-blocking UX to this durable EOS
authority boundary.
