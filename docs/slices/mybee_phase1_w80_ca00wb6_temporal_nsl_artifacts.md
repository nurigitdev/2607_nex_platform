# W80-CA00W-B.6: NSL Source, Schema, And Artifact Admission

## Status

- State: COMPLETE
- Parent: `W80-CA00W-B`
- Domains: D12 Project, D04 Accounting
- Runtime activation: deferred to `W80-CA00W-B.7`
- DB migration: none
- New process, worker, queue, or image: none
- Remote provider: not required

## Product Boundary

This Slice admits the temporal Project and Project P&L READ artifacts without
making them runtime-selectable.

1. `PROJECT.PROJECT.LIST` and `PROJECT.PROJECT.GET` are recovered from the
   authoritative NSL repository at revision
   `f5d899bb611ee2cd65ce9f6544ed6e51b450b7d4` and adapted to the temporal
   owner-service contract.
2. `FINANCE.PROJECT_PNL.LIST` and version 2 of
   `FINANCE.PROJECT_PNL.GET` bind to the B.5 temporal P&L owner handlers.
3. The four sources compile with the already admitted NSL `0.2.1` wheel. No
   compiler or runtime change is introduced.
4. Request and response schemas are hash-bound to the artifact admission and
   exposed from the EOS OpenAPI contract.
5. One signed NSP contains the existing governed D04/D12 release plus the four
   temporal READ skills. Separate D04 and D12 manifests expose the ownership
   partition without creating separate runtime packages.
6. Source, schema, OpenAPI, catalog, package, public-key, semantic, and artifact
   digests are fail-closed and reproducible.
7. The admission state is `SIGNED_ARTIFACT_ADMITTED_NOT_ACTIVE` and
   `runtime_selectable=false`. Registry, runtime admission/activation locks,
   and Compose remain unchanged.

## Admitted Operations

| Domain | Operation | Skill version | OA action |
|---|---|---:|---|
| D12 | `PROJECT.PROJECT.LIST` | `2.0.0` | `project:project:read` |
| D12 | `PROJECT.PROJECT.GET` | `2.0.0` | `project:project:read` |
| D04 | `FINANCE.PROJECT_PNL.LIST` | `1.0.0` | `project:pnl:read` |
| D04 | `FINANCE.PROJECT_PNL.GET` | `2.0.0` | `project:pnl:read` |

## Release Evidence

- Artifact admission:
  `deployment/locks/ae-mybee-w80-ca00wb-temporal-read-artifact-admission.v1.json`
- Signed package:
  `domains/mybee/skills/m1_checkpoint/mybee-w80-ca00wb-temporal-reads.v9.nsp`
- Tool catalog:
  `domains/mybee/skills/m1_checkpoint/tool_catalog.v7.json`
- Package hash:
  `sha256:504bfb86acc113c069966d78161100005e12f2d6e24401e8f22c2389a25eecbe`
- Admission content hash:
  `sha256:4c46dbe3ebee37529bdaa15466df4e8b8f20573abc1dd90e5104d1d8bb580e63`
- Signature: Ed25519, verified against the checked-in v9 public key

## Compatibility Reconciliation

- The B.1 entry audit still preserves its original `ABSENT` route/source
  baseline, but recognizes the exact later inactive artifact admission.
- The V.1 inventory records the four new EOS OpenAPI operations while keeping
  the active capability count at `11`.
- The V.3 boundary guard classifies the four sources as
  `SIGNED_ARTIFACT_ADMITTED_NOT_ACTIVE`; it does not treat them as installed or
  runtime-active.
- Existing `FINANCE.PROJECT_PNL.GET` v1 source and active release remain
  immutable for replay compatibility.

## Verification

- Focused B.1-B.6, compatibility, artifact, and admission regression:
  `231 passed`
- Artifact builder check: PASS (`4` skills, signature and all digests exact)
- Contract validation: PASS (`298` schemas, `325` examples,
  `262` negative examples, `10` OpenAPI documents)
- AE Slice Gate:
  - `7954 passed, 58 skipped`
  - statement coverage: `96.34%`
  - branch coverage: `94.24%`
  - contract validation, Golden Journey transition audit, product dependency
    audit, and AE coverage ownership audit: PASS
- AE product coverage: statement `96.87%`, branch `94.48%`
- `ruff` and `git diff --check`: PASS

## Next Boundary

`W80-CA00W-B.7` may bind these exact immutable artifacts into the product
capability registry, admission/activation/rollback locks, installed AE
adapters, Compose/OCI packaging, readiness, and the planned Checkpoint Gate.
It must not rebuild the sources with different business semantics.
