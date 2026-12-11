# W80-CA00S.1 Source Audit and Canonical Budget Contract Freeze

## Status

- State: CLOSED
- Date: 2026-12-11
- Database migration: none
- Product API or runtime change: none
- Remote provider: not required
- Next Slice: `W80-CA00S.2`

## Source Audit

The source-backed NeX-EOS migration head at entry is
`2566_eos_approval_authority_role_routing`. The existing Budget foundation is
still migration `2542_eos_budget_project_binding`:

1. `eos_budget` is an immutable, approved-only amount authority with exact
   `BUSINESS_FORMAL` proof and fresh OA `finance:budget:approve` authorization;
2. `eos_project_budget_binding` is an immutable Project allocation revision
   with exact proof and fresh OA `finance:budget:bind` authorization;
3. `eos_project_pnl_projection` is a rebuildable read model and cannot authorize
   spend;
4. no annual Budget Book, request/review revision, commitment ledger, or Budget
   execution projection is active in product runtime; and
5. EOS owns Budget business state while WC, OA, AE API, and AE Web retain their
   existing approval, authorization, facade, and presentation ownership.

## Corrective Source Findings

The legacy binding capacity query sums every row of one Budget revision. Because
binding rows are append-only, a naive second binding revision would count both
the old and new amount. The legacy query also scopes capacity to one exact
`budget_version`, so a new Budget revision does not implicitly carry child
bindings forward.

W80-CA00S therefore freezes these rules before adding storage:

- only `MAX(binding_version)` for each `binding_id` is current authority;
- prior binding revisions remain audit history and do not consume capacity;
- only `MAX(budget_version)` for each `budget_id` is current amount authority;
- a new Budget revision never implicitly rebinds a Mother or child Project;
- changed Mother and selected-child bindings are appended explicitly and
  atomically by the approved finalizer; and
- unchanged child bindings remain explicit current authority only when the new
  finalizer carries their referenced authority forward under the frozen
  compatibility rule.

The implementation must replace the legacy all-row capacity interpretation
before admitting an amended allocation. It must not hide this issue with fixture
amounts or a one-off reconciliation script.

## Canonical Contract

The machine-readable contract is frozen at
`docs/transition/MyBee_Phase1/NeX_MyBee_W80_CA00S_Canonical_Budget_Contract_v1.0.json`.
It fixes:

- `CHILD_ONLY` as the default and `MOTHER_AND_CHILD` as the only opt-in policy;
- `MOTHER_DIRECT`, `CHILD_PROJECT`, and `UNALLOCATED_POOL` as non-overlapping
  authority partitions;
- `INITIAL`, `INCREASE`, `DECREASE`, `TRANSFER`, and `POLICY_CHANGE` as governed
  amendment kinds;
- standard committee approval for the Mother and a separate `BUSINESS_FORMAL`
  activation for a child;
- `DIRECT`, `CHILDREN`, and `CONSOLIDATED` P&L views;
- EOS migrations `2567` through `2570` for Slices `.2`, `.3`, `.5`, and `.6`;
- reuse of existing Budget, binding, business-operation, outbox, approval, and
  RuntimeJob structures; and
- one shared product contract for both posting modes with no Tenant, Project,
  Account, amount, or scenario branch in product code.

## Entry Gates for Remaining Slices

1. `.2` may create only the annual Budget Book and lifecycle boundary.
2. `.3` owns request/revision/line persistence and target partition semantics.
3. `.4` must finalize the Budget and all changed bindings in one EOS business
   transaction without another queue or approval store.
4. `.5` must use authoritative rows under lock or equivalent compare-and-swap;
   projection lag cannot authorize spend.
5. `.6` consumes commitments during Journal posting and keeps P&L read-only.
6. `.7` uses one AE facade for menu and IA paths and never accepts browser-owned
   UUID authority.
7. `.8` accepts both posting policies with actual PostgreSQL and Playwright.

## Verification

- machine-readable contract/source reconciliation: PASS;
- migration reservation order and identifier lengths: PASS;
- focused contract and historical Budget regression: `53 passed`;
- EOS Slice Gate: `2,930 passed`, `81 skipped`; statement `96.70%`, branch
  `94.59%`;
- contract validation: PASS (`284` schemas, `324` examples, `261` negative
  examples, and `10` OpenAPI documents);
- Golden Journey transition and product dependency audits: PASS;
- evidence: `reports/quality/w80-ca00s1-eos-slice-gate.json`;
- `git diff --check`: PASS.

## Decision

W80-CA00S.1 is CLOSED. Implementation may proceed to `.2` only under the frozen
revision, partition, approval, and productization rules above.
