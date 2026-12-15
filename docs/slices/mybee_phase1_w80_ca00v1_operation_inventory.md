# W80-CA00V.1 Executable Operation Inventory and Exact Activation Truth

**Status:** CLOSED

**Date:** 2026-12-15

## Scope

This Slice freezes a source-generated inventory across the installed AE Web
surface, AE facade evidence, EOS OpenAPI operations, the frozen W70 Tool
inventory, NSL sources, signed release, Product Capability Registry, runtime
admission, and runtime activation decision.

It does not change runtime selection, database state, process topology, or the
frozen W70 inventory.

## Delivered

- Added `domains/mybee/skills/agent_erp_operation_surface.v1.json` as the
  reviewable installed feature-family inventory.
- Added `scripts/quality/run_mybee_w80_ca00v1_operation_inventory.py` to
  generate the complete operation matrix and fail closed on drift.
- Added top-level AE-owned tests so the inventory participates in the ordinary
  AE Slice Gate.
- Generated the ignored evidence report at
  `reports/quality/mybee-w80-ca00v1-operation-inventory.json`.

## Source Truth

| Boundary | Exact result |
| --- | ---: |
| Protected AE Web routes | 15 |
| Installed feature families | 15 |
| EOS OpenAPI operations | 136 |
| EOS `FINANCE.*` / `PROJECT.*` operations | 94 |
| Frozen W70 canonical Tools | 18 |
| Current W70 plus admitted W80 Tools | 19 |
| Runtime-selectable capabilities | 4 |

The four active capabilities are identical across the signed release,
Product Capability Registry, runtime admission lock, and activation lock.

`FINANCE.PROJECT_PNL.RECONCILE` is the only active operation absent from the
frozen W70 18-Tool inventory. This is an admitted W80 extension backed by
`contracts/admissions/nex_eos/w80_project_pnl_operation_admission.v1.json`,
its NSL source, current signed release, registry, admission, and activation
locks. The W70 source inventory remains unchanged for historical integrity.

## Drift Guards

The Slice fails closed when:

- an installed protected Web route has no feature-family row;
- a feature source or declared operation is absent;
- any of the four activation authorities disagrees;
- an active capability lacks its exact signed NSL source or OpenAPI operation;
- an unrecorded post-W70 active extension appears; or
- the exact W70, current canonical, or active counts drift.

## Verification

```text
mybee_w80_ca00v1_operation_inventory=pass features=15 owner_ops=136 canonical_tools=19 active=4 issues=0
```

Focused tests cover the exact repository truth, all four execution classes,
descriptor-versus-runtime state, post-W70 extension admission, activation-lock
drift, feature-surface drift, and evidence report generation.

The ordinary AE Slice Gate also passed without weakening its thresholds:

- tests: `7787 passed`, `58 skipped`;
- statement coverage: `96.37%` (threshold `95.00%`);
- branch coverage: `94.29%` (threshold `94.00%`);
- contract validation: 286 schemas, 325 examples, 262 negative examples,
  and 10 OpenAPI documents;
- Golden Journey transition audit: PASS;
- demo/product dependency audit: PASS; and
- AE coverage ownership: PASS with no ownership conflicts.

## Decision

W80-CA00V.1 is closed with no runtime change, migration, new process, worker,
or queue. W80-CA00V.2 may now audit convergence on the existing canonical
owner-service handlers.
