# W80-CA00S.8B.4A Atomic Initial Budget and D12/PA Dependency Reconciliation

**Version:** v1.0  
**Status:** APPROVED / PRE-IMPLEMENTATION  
**Date:** 2026-12-11  
**Parent:** W80-CA00S.8B v1.1  
**Precedes:** W80-CA00S.8B.4

## 1. Purpose

W80-CA00S.8B.4 must finalize an ACCOUNT_DETAILED Project application in one
EOS transaction: ACTIVE Project, deterministic INITIAL BudgetRequest, Budget
Book authority, Account Budgets, and Project Budget bindings either all commit
or all roll back.

The current source contains a dependency that prevents that transaction from
being implemented literally. `eos_project_budget_binding` requires an approved
D12 WorkCodeSet revision through both a non-null column and a database foreign
key. The installed D12 activation flow, however, runs only after the Project
lifecycle event has reached AE and the actual Project Agent identity has been
persisted. EOS cannot make that cross-service asynchronous result part of its
local database transaction.

This amendment reconciles the dependency without inventing a provisional PA,
weakening Project approval, or creating a second Budget authority store.

## 2. Source-Backed Conflict

The existing boundaries are individually valid but form a cycle when combined:

1. final Project approval creates the ACTIVE Project and emits lifecycle
   lineage;
2. AE consumes that lineage and creates the deterministic PA identity;
3. the PA identity participates in D12 WorkCodeSet activation;
4. Project Budget binding currently requires that approved WorkCodeSet; and
5. ACCOUNT_DETAILED Project approval requires the binding in step 1's EOS
   transaction.

Calling AE synchronously from the EOS transaction would create a distributed
transaction without atomic commit. Pre-creating a supposedly approved D12 set
with an unobserved PA would turn expected identity into false evidence. Delaying
the initial binding until D12 activation would violate the v1.1 all-or-nothing
ACCOUNT_DETAILED contract.

## 3. Reconciliation Decision

### 3.1 Separate accounting authority from Agent execution readiness

Project Budget binding and D12 WorkCodeSet prove different things:

- Project Budget binding proves that an approved amount is available to one
  Project under one Account Budget and exact approval lineage.
- D12 WorkCodeSet proves that the Project's operational work-code configuration,
  human PM, members, and actual PA identity are ready for Agent execution.

The initial Project committee case already contains an explicit human finance
stage and binds the exact Project application revision and Budget intent.
Therefore its composite proof is a valid authority basis for the exact initial
Project Budget binding. It must not be forced through a second D12 approval or
Budget BUSINESS_FORMAL case.

### 3.2 Authority-basis variants

`eos_project_budget_binding` remains the single approved Project Budget
authority store. Its authority basis becomes explicit:

| Authority basis | Use | WorkCodeSet requirement |
| --- | --- | --- |
| `D12_WORK_SET` | Existing BudgetRequest activation and later amendment compatibility | exact approved D12 revision required |
| `PROJECT_COMMITTEE_INITIAL` | Exact ACCOUNT_DETAILED authority created by final Project approval | D12 revision must be absent; exact composite Project proof required |

An additive EOS migration may:

- add a non-null `authority_basis_kind` after backfilling existing rows as
  `D12_WORK_SET`;
- add immutable `authority_basis_ref` and `authority_basis_hash` columns;
- backfill legacy authority references and hashes from the exact joined D12
  WorkCodeSet revision;
- make `approved_work_set_revision` nullable while retaining its foreign key;
  and
- add a check constraint requiring the WorkCodeSet revision exactly for
  `D12_WORK_SET` and prohibiting it for `PROJECT_COMMITTEE_INITIAL`.

No parallel binding table, queue, or mutable authority projection is allowed.

### 3.3 Exact initial authority lineage

For `PROJECT_COMMITTEE_INITIAL`, EOS records:

- the Project approval case and application revision reference;
- the composite approval hash;
- the Budget intent hash;
- the final finance-stage decision hash and deciding human principal;
- the deterministic INITIAL BudgetRequest revision reference and hash; and
- the resulting Budget and binding hashes.

The repository must revalidate the exact application revision, all required
decisions, finance SoD, current OA finance authority, Budget Book/Account
authority, and Project state in the same transaction. A missing or changed
value fails closed.

### 3.4 D12 and PA remain mandatory for Agent execution

Project lifecycle publication and PA synchronization remain asynchronous and
restart-safe. D12 activation continues only after AE has persisted the actual
PA identity and evidence. Budget activation does not imply D12 readiness, and
D12 readiness does not create or expand Budget authority.

PA-controlled operations must continue to require the canonical Project
business-readiness projection. Human/product accounting operations use their
own OA, Project, Budget, evidence, and SoD gates and must not treat a missing PA
as a reason to rewrite an already approved Budget.

## 4. State and Failure Semantics

The two axes are projected independently:

| Budget readiness | Agent readiness | Meaning |
| --- | --- | --- |
| `BUDGET_APPROVED` | not ready | Accounting authority exists; PA automation remains blocked |
| not approved | ready | D12 is configured, but no spending authority exists |
| `BUDGET_APPROVED` | ready | Both accounting authority and PA execution prerequisites exist |
| blocked | any | No new spend may be admitted through the blocked Budget authority |

ACCOUNT_DETAILED finalization remains one EOS transaction. Failure in Project,
BudgetRequest, Budget Book, Budget, binding, entitlement, lifecycle outbox, or
result lineage rolls back the complete mutation. AE/D12 delivery failure after
commit is retried through existing durable lifecycle delivery and does not
partially undo accounting approval.

ROUGH behavior is unchanged: Project activation produces
`BUDGET_DETAIL_REQUIRED` and no BudgetRequest, Budget, or binding authority.

## 5. Replay and Compatibility

- Existing bindings retain their D12 authority basis and hashes.
- Existing external Project Budget binding API payloads continue to require an
  approved WorkCodeSet revision and resolve to `D12_WORK_SET`.
- `PROJECT_COMMITTEE_INITIAL` is internal to the atomic Project finalizer and
  cannot be selected by a browser or ordinary BudgetRequest caller.
- Exact replay returns the same Project, INITIAL request, Budget Book, Budget,
  binding, lifecycle, entitlement, and outbox identities.
- Reusing an identity with another authority kind, proof, Budget intent, or
  line semantics fails with a typed conflict.
- Later Budget amendments continue through the existing BudgetRequest and
  BUSINESS_FORMAL flow. They do not reuse the initial committee proof.

## 6. Prohibited Alternatives

The implementation must not:

1. call AE inside an open EOS transaction;
2. persist an unobserved PA as approved identity evidence;
3. remove D12 readiness from PA-controlled operations;
4. delay ACCOUNT_DETAILED initial Budget binding until an asynchronous PA job;
5. create a second initial Budget approval case;
6. weaken the BudgetRequest ACTIVE Project guard;
7. use fixed Tenant, Company, Account, Project, amount, or Live Journey values;
   or
8. add a scenario-specific queue, worker, or authority table.

## 7. Implementation Order

`W80-CA00S.8B.4` resumes with the following internal order:

1. additive authority-basis migration and legacy D12 backfill;
2. compatible Project Budget binding command/repository hardening;
3. deterministic INITIAL BudgetRequest lineage persistence;
4. atomic Mother/child finalizer using existing in-session repositories;
5. ROUGH Project-only readiness projection;
6. replay, semantic collision, injected rollback, and restart tests; and
7. actual EOS/WC/OA PostgreSQL Checkpoint.

The finalizer may reuse existing Budget Book, Budget, Project binding,
Project/member/Company binding, entitlement, lifecycle, business-operation,
idempotency, and outbox stores. It must not duplicate their mutation logic when
an in-session repository already exists.

## 8. Acceptance

Closure requires all of the following:

1. legacy D12-backed bindings survive migration and replay unchanged;
2. one detailed composite approval creates Project and exact initial Budget
   authority atomically without a D12 row or second approval case;
3. a later actual PA/D12 activation reaches business readiness without changing
   initial Budget authority;
4. PA execution is denied before D12 readiness even when Budget is approved;
5. accounting spend is denied without Budget authority even when D12 is ready;
6. injected failure at each finalizer stage leaves no Project, request, Budget,
   binding, lifecycle, entitlement, business operation, or outbox residue;
7. exact replay is idempotent and semantic drift fails closed;
8. ROUGH activation creates no spend authority; and
9. actual EOS/WC/OA PostgreSQL tests and the EOS Slice Gate preserve or improve
   the current branch-coverage baseline.

## 9. Decision

W80-CA00S.8B.4A is approved as the corrective authority for the D12/PA
dependency discovered at W80-CA00S.8B.4 entry. It narrows D12 to operational
Agent readiness and admits the exact composite Project committee proof as the
authority basis for initial Project Budget binding. All other W80-CA00S.8B
v1.1 decisions remain unchanged.
