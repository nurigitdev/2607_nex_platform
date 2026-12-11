# W80-CA00S.8B.3 Composite Project and Initial Budget Approval

Status: **CLOSED**
Closed: 2026-12-11

## Decision

An initial Project Budget is approved inside the same immutable Project
application approval case. It does not create a second Budget approval case.
Every positive initial Budget requires exactly one human finance stage whose
current OA authority includes both the `finance_approver` role and
`finance:budget:approve` scope.

Organization-ladder stages remain directly assigned. The finance stage is an
authority role pool and uses the existing WC atomic claim boundary. Expert
Agent analysis may be disabled, optional, or required by policy, but remains
hash-bound advisory evidence. It cannot claim a stage, advance the case, or
replace human approval.

## Implementation

- EOS persists the exact Budget intent hash, composite approval contract hash,
  advisory policy, and optional immutable advisory evidence on the existing
  Project approval case.
- Project approval stage bindings now support either an organization-ladder
  principal or an `AUTHORITY_ROLE` pool. Database constraints prevent mixed or
  incomplete bindings.
- WC work items expose the existing authority-role-pool contract for the
  finance stage; no new WC queue or claim table was introduced.
- EOS revalidates fresh OA role and Budget approval scope when the WC decision
  returns. WC authorization alone is not accepted as final Budget authority.
- Advisory evidence is bound to the exact application revision and Budget
  intent, has a bounded validity interval, and is revalidated on read.
- Approval-policy persistence now records all stage routing fields even when
  organization and authority-role stages are mixed in one policy.
- Migration `2572_eos_project_budget_composite_approval` is additive and
  generalizes existing approval and stage-binding tables without creating a
  new table or queue.
- Budget-bearing Project review projection v2 exposes safe composite and
  advisory information. Legacy Project approval contracts remain compatible.
- Final approval of a v3 Project application deliberately fails closed until
  W80-CA00S.8B.4 activates the atomic Project, Budget Book, Budget, and binding
  finalizer.
- The older W80-CA00S.8 protected runner now derives current migration heads
  from repository inventory while retaining mandatory baseline migration
  admission. Future additive migrations no longer require a hard-coded head
  edit.

## Verification

- Focused composite approval tests: 30 passed.
- Project application, approval policy, WC claim, OA entitlement, and Budget
  intent regression: 326 passed with 6 protected tests intentionally disabled
  in that local run.
- Actual PostgreSQL protected checkpoint:
  - EOS migration and Project approval restart/finalization boundary: passed;
  - WC concurrent authority-role claim and restart projection: passed; and
  - OA Project entitlement restart and authorization decision: passed.
- Each protected test used the corresponding `nex_*_test` database; EOS used an
  isolated schema and removed it after execution.
- EOS ownership Slice Gate: 3108 passed, 85 protected skips, statement coverage
  96.78%, and branch coverage 94.85%.
- Branch coverage remained above the preceding 94.83% EOS baseline.
- Contract validation: 285 schemas, 324 examples, 261 negative examples, and
  10 OpenAPI documents passed.
- Golden-journey transition and demo/product dependency audits passed.
- Ruff and `git diff --check` passed for changed implementation and tests.
- Remote model providers were not required.
