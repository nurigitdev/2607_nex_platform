# W80-CA00S.8B.5 AE/Web Budget Detail Admission

Status: **CLOSED**
Closed: 2026-12-13

## Decision

AE and AE Web expose the Project application Budget intent and readiness
without becoming Budget authority. EOS remains the authoritative owner of
Project application revisions, composite approval, exact Budget authority,
and spend availability.

Budget approval and direct spending are separate projections:

- `BUDGET_APPROVED` means an admitted Budget authority exists;
- `AVAILABLE` means the current Project has a valid direct spending binding;
- a `CHILD_ONLY` Mother Project may be Budget-approved while direct spending
  remains `BLOCKED`; and
- a ROUGH application remains `BUDGET_DETAIL_REQUIRED` until a finance-
  authorized principal admits exact account detail.

## Implementation

- The Project application editor supports mutually exclusive `ROUGH` and
  `ACCOUNT_DETAILED` Budget modes, the authoritative business account catalog,
  account lines, rationale, validity dates, currency, and deterministic totals.
- Project and approval projections show Project readiness, Budget readiness,
  and spend availability independently. Approval detail renders either the
  ROUGH ceiling or the exact account-line set instead of internal identifiers.
- `EosProjectInitialBudgetDetailAdmissionService` admits exact detail only for
  an approved ROUGH application and requires fresh OA
  `finance:budget:approve` scope plus the `finance_approver` role.
- The applicant cannot self-admit the detail. Ceiling, currency, Project
  scope, validity dates, and context are immutable; account detail must equal
  the approved ceiling exactly.
- Detail admission reuses the W80-CA00S.8B.4 Budget finalizer and existing
  BudgetRequest, Budget, and binding structures. No new table, queue, or
  migration was introduced.
- Exact replay resolves against the frozen Project application context rather
  than mutable Budget Book state created by the first admission.
- The public AE facade forwards the session-bound request while EOS verifies
  both service and current user authority. Malformed EOS readiness receipts
  fail closed as a typed upstream error.
- Existing Project application consumers remain compatible and now receive
  explicit `LEGACY_NOT_DECLARED` and blocked-spend projections when no Budget
  intent was declared.

## Corrective Findings

- A domain `EosProjectBudgetIntentError` initially escaped the detail-
  admission API as an untyped server error. It is now normalized to the
  contract's typed 422 failure without weakening fail-closed validation.
- Legacy Project tests assumed Budget readiness from Project activation alone.
  Their expectations now preserve the new Budget/spend separation.
- The first AE Slice Gate exposed one uncovered malformed-receipt branch in
  the facade. A focused negative test closed the branch while retaining the
  existing coverage threshold.

## Verification

- EOS focused regression: 54 passed, 2 protected skips.
- EOS Slice Gate: 3133 passed, 87 protected skips, statement coverage 96.77%,
  and branch coverage 94.86%.
- `project_initial_budget_detail_admission.py` reached 99.39% statement and
  97.83% branch coverage.
- AE Slice Gate: 7673 passed, 57 protected skips, statement coverage 96.29%,
  and branch coverage 94.10%.
- `project_application_facade.py` reached 97.83% statement and 94.40% branch
  coverage.
- React focused regression: 35 passed across three files; JavaScript approval
  client regression: 11 passed.
- AE Web TypeScript checking and production build passed. Existing third-party
  `use client` and bundle-size messages remained non-blocking warnings.
- Actual `nex_eos_test` PostgreSQL ROUGH-to-detail admission smoke passed with
  one protected test and no residue.
- Contract validation passed for 285 schemas, 324 examples, 261 negative
  examples, and 10 OpenAPI documents.
- Evidence reports:
  - `reports/quality/w80-ca00s8b5-nex-eos.coverage.json`
  - `reports/quality/w80-ca00s8b5-nex-ae-api.coverage.json`
- Remote model providers were not required.

## Handoff

W80-CA00S.8B.6 may now connect IA draft and clarification, PA detail
assistance, installed composition, generalized restart/ACK-loss handling, and
cross-Tenant protection to these product contracts. AI output remains a draft
or advisory input and cannot create Budget authority without the same EOS and
OA admission boundary.
