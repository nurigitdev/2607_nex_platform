# W80-CA00O.6 Installed Project Seed Retirement

## Status

- State: CLOSED
- Date: 2026-12-04
- Remote provider: not required
- Database migration: none
- Product runtime behavior added: none

## Retirement Boundary

The canonical installed tenant-to-Journal journey previously called the shared
M1 acceptance seed, which created ACTIVE Projects, company bindings,
memberships, entitlement/lifecycle events, expected Project Agents, Project
work-code sets, an allocation plan, and a Project-scoped accounting policy.
Those rows made the downstream journey pass without proving Project application
and committee approval.

The shared support now exposes an explicit `include_project_outcomes` boundary.
Its default remains `True` to preserve historical acceptance callers. The
installed product runner always passes `False`, reports
`installed_project_seed_profile=MASTER_DATA_ONLY`, and checks that all Project
outcome counters are zero. It retains only prerequisite master data such as the
LegalEntity, NVT Project catalog entry, organization, accounting period, COA,
FX, and unscoped business-approval policy.

The installed runner's direct second-approver membership, entitlement snapshot,
and scenario policy mutation helper was removed. A source-admission residue
guard rejects direct Project creation, membership, lifecycle/entitlement,
work-code, allocation, or an opt-in Project outcome call from the installed
master-data seed.

## Sequencing Decision

This Slice intentionally does not synthesize a replacement Project. Until
`W80-CA00O.7` drives the real Project application, committee decision, and
handoff convergence, the installed downstream journey must fail closed rather
than silently restore a shortcut.

## Verification

- Installed source/profile focused tests: `16 passed`
- Existing W70/W80 shared acceptance compatibility regression: `47 passed`
- AE Slice Gate: `6/6`, `7363 passed`, `57 skipped`; overall statement
  `96.34%`, branch `94.30%`; ownership-scoped product statement `96.90%`,
  branch `94.56%`
- O.5/O.6 AE coverage JSON exact comparison: statement `96.3361%` and branch
  `94.3009%` in both runs; no coverage regression
- No migration, new queue, Project seed table, or scenario-specific product
  branch was introduced.

The AE Slice Gate is the release check for this script-owned change; actual
multi-service PostgreSQL and Playwright execution remains assigned to O.8 after
O.7 rebinding.
