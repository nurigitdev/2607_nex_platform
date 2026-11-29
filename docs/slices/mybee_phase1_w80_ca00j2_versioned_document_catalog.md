# W80-CA00J.2 Versioned Document Catalog and Activation Policy

## Status

IMPLEMENTED / SLICE GATE PASSED

## Product Boundary

- Added immutable, tenant-scoped electronic-approval catalog definitions.
- Separated mutable activation state from immutable definition and template
  semantics.
- Preserved each historical definition version and admitted at most one ACTIVE
  version per tenant and document type.
- Added bounded declarative templates with canonical digests; executable HTML,
  scripts, remote URLs, and arbitrary controls are not admitted.
- Seeded the W80-CA00J.1 inventory as DESIGN_CANDIDATE only.
- Enforced sequential REVIEWED, ADMITTED_INACTIVE, ACTIVE, and RETIRED
  transitions.
- Required empty blockers, handler binding, OA action, approval-policy binding,
  effective time, and renderer compatibility before runtime activation.

## Storage

- Migration `2553_eos_electronic_approval_catalog` adds:
  - `eos_ea_doc_definition` for immutable versioned semantics;
  - `eos_ea_doc_activation` for state, blockers, effective interval, and
    optimistic version.
- PostgreSQL triggers reject definition mutation/deletion and activation
  identity mutation/deletion.
- A partial unique index permits at most one ACTIVE version per tenant and
  document type.

## Verification

- W80-CA00J.1/.2 focused tests: `55 passed`.
- Catalog focused coverage: `99%` with branch measurement enabled.
- NeX-EOS Slice Gate: `2505 passed`, `69 skipped`.
- NeX-EOS statement coverage: `96.39%` (`95.00%` threshold).
- NeX-EOS branch coverage: `94.20%` (`94.00%` threshold).
- Contract validation: passed (`280` schemas, `322` examples, `260` negative
  examples, `10` OpenAPI documents).
- Golden-journey transition audit: passed.
- Demo/product dependency audit: passed.
- Migration inventory: `2553_eos_electronic_approval_catalog` is the latest EOS
  migration and uses the bounded table names `eos_ea_doc_definition` and
  `eos_ea_doc_activation`.
- `git diff --check`: passed.

Actual PostgreSQL migration/state smoke remains part of the W80-CA00J.3
Checkpoint Gate.
