# W80-CA00S.8B.2 Project Revision Budget Admission

Status: **CLOSED**
Closed: 2026-12-11

## Decision

The EOS Project application service, not the browser, owns initial Budget
context resolution. A business request may provide only ROUGH or
ACCOUNT_DETAILED Budget facts. EOS derives whether the application is an
`ANNUAL_MOTHER` or `CHILD_PROJECT`, binds the active Budget Book when one
exists, and computes the immutable intent hash.

For a Company and fiscal year:

- no Budget Book means the application is the candidate annual Mother;
- an effective ACTIVE Budget Book means the application is a Child of that
  Book's ACTIVE Mother Project; and
- a known but non-ACTIVE or period-incompatible Book fails closed instead of
  silently creating another Mother.

Browser-supplied Company, NVT, parent Project, context kind, Book identity, and
intent hash are not authority. Company and hierarchy defaults are resolved by
EOS from authoritative state.

## Implementation

- Project application v3 stores the canonical Budget intent and a safe,
  non-UUID authority projection in the existing revision `payload_json`.
- No table or migration was added. Existing v1/v2 applications retain their
  exact payload and review-display contracts.
- ACCOUNT_DETAILED lines must resolve to an ACTIVE Company COA account and an
  APPROVED, postable Company account policy whose validity and allowed
  currency cover the requested period.
- Annual Mother lines default to `UNALLOCATED_POOL`; Child lines cannot select
  a Mother partition or posting policy.
- Budget-bearing applications expose strict
  `eos_project_application_review_display.v2`; legacy reviews continue to emit
  the unchanged v1 schema.
- The Project application API accepts business Budget facts only. Composite
  approval policy, finance-stage execution, and atomic Project/Budget
  finalization remain owned by W80-CA00S.8B.3 and W80-CA00S.8B.4.

## Verification

- W80-CA00S.8B.1/.2 focused tests: 53 passed.
- Existing Project application and approval regression: 189 passed, 4
  protected PostgreSQL skips.
- Focused product modules: 96% combined statement/branch-aware coverage;
  `project_budget_intents.py` reached 99% with one defensive branch remaining.
- Contract tree: 285 schemas, 324 examples, 261 negative examples, and 10
  OpenAPI documents passed validation.
- Ruff checks passed for all changed implementation and test modules. The
  repository's pre-existing monolithic `nex_eos.__init__` ordering debt was
  not mechanically reformatted.
- Remote providers were not required.
