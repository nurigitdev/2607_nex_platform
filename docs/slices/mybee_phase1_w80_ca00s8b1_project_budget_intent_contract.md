# W80-CA00S.8B.1 ProjectBudgetIntent and Composite Proof Contract

Status: **CLOSED**
Closed: 2026-12-11

## Decision

Project application Budget planning is an immutable, domain-separated contract
and is not approved spending authority. The contract admits exactly one of:

- `ROUGH`, with one non-negative ceiling and no Account lines; or
- `ACCOUNT_DETAILED`, with positive, contiguous, non-duplicated Account lines.

`ANNUAL_MOTHER` and `CHILD_PROJECT` contexts have distinct posting-partition
rules. Child applications cannot select a Mother posting policy or partition.
Mother direct authority requires `MOTHER_AND_CHILD`; otherwise detailed lines
default to `UNALLOCATED_POOL`.

## Implementation

`nex_eos.project_budget_intents` adds:

- strict `eos_project_budget_intent.v1` normalization;
- canonical four-decimal amount and fiscal/effective-period admission;
- domain-separated `EOS-PROJECT-BUDGET-INTENT-V1` hashing;
- v1/v2 read compatibility and v3 Project application binding;
- Project-period containment validation; and
- deterministic composite approval requirements bound to the application
  revision hash and Budget intent hash.

Every positive initial Budget requires a human `FINANCE_REVIEW` authority with
fresh `finance:budget:approve`. Expert analysis is `EXPERT_ADVISORY` and cannot
replace a human stage. Exact detailed authority selects atomic Project/Budget
finalization, ROUGH selects non-spendable detail admission, and zero ROUGH
selects Project-only finalization.

No table, migration, queue, API cutover, provider dependency, Tenant fixture,
or approved Budget mutation was introduced. EOS authority lookup and submit
cutover remain owned by W80-CA00S.8B.2.

## Verification

- Focused contract tests: 45 passed.
- New module statement coverage: 100%.
- New module branch coverage: 100%.
- Existing Project application and approval regression: 137 passed, 4
  protected PostgreSQL skips.
- Python compilation and Ruff checks passed.
- Remote providers were not required.
