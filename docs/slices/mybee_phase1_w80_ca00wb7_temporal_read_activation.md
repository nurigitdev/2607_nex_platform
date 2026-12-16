# W80-CA00W-B.7: Product Capability Registry And Installed Activation

## Status

- State: COMPLETE
- Parent: `W80-CA00W-B`
- Runtime profile: `VERIFIED_PRODUCT_RELEASE`
- DB migration: none
- New process, worker, queue, or image: none
- Remote provider: not required

## Product Boundary

This Slice activates the exact immutable artifacts admitted in B.6 through the
existing AE Agent Runtime worker and EOS owner-service handlers.

1. The product registry advances to `ae-product-capability-registry.mybee-m1.v10.json`.
2. `PROJECT.PROJECT.LIST`, `PROJECT.PROJECT.GET`, and
   `FINANCE.PROJECT_PNL.LIST` become newly runtime-selectable.
3. `FINANCE.PROJECT_PNL.GET` retains its canonical capability ID and advances
   from skill version `1.0.0` to temporal version `2.0.0`.
4. The active capability count advances from `11` to `14`; there is no
   duplicate P&L GET capability.
5. Four strict AE adapters POST to the canonical EOS temporal handlers with
   tenant, subject, and optional company authority headers. They reject
   malformed selectors, stale authority, response identity drift, hash drift,
   timeout, network loss, and provider rejection.
6. The existing AE Runtime worker, Product Coordinator, accounting-allocation
   coordinator, Compose topology, and OCI image are reused. No independent
   Product Operation process is introduced.
7. Product Coordinator v10 and accounting-allocation coordinator v4 contain no
   new business behavior; they rebind the unchanged coordinator contracts to
   the immutable registry v10 hash so startup remains fail-closed.

## Immutable Release Set

- Signed release: `deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v9.json`
- Product registry: `deployment/environments/ae-product-capability-registry.mybee-m1.v10.json`
- Runtime admission: `deployment/locks/ae-mybee-m1-runtime-admission.v10.json`
- Runtime activation: `deployment/locks/ae-mybee-m1-runtime-activation.v10.json`
- Runtime rollback: `deployment/locks/ae-mybee-w80-ca00wb7-temporal-read-rollback.v1.json`
- Product Coordinator activation/rollback: v10
- Accounting allocation coordinator activation/rollback: v4
- Tool catalog: `domains/mybee/skills/m1_checkpoint/tool_catalog.v7.json`
- Signed package: `domains/mybee/skills/m1_checkpoint/mybee-w80-ca00wb-temporal-reads.v9.nsp`

The runtime rollback returns to admission/activation v9, removes the three new
capability IDs, and restores `FINANCE.PROJECT_PNL.GET` v1. It does not require a
database rollback or process-topology change.

## Hash Evidence

- Package hash:
  `sha256:504bfb86acc113c069966d78161100005e12f2d6e24401e8f22c2389a25eecbe`
- Signed release hash:
  `sha256:9a7302d54d576cf08eb2b50f2a65d8a741ef89fcd40061e299f7a1446a6e21f6`
- Runtime activation hash:
  `sha256:4d5fc13234c2e568ffc80c945a30722c256c45632170479c46b1af38bc256ba7`

## Verification

- Release and runtime builders in check mode: PASS
- Product deployment audit: PASS, no demo/fixture runtime dependency
- Focused activation, adapter, coordinator, compatibility, and deployment
  regression: `210 passed`
- OCI context and image-contract regression: `59 passed`
- `ruff`: PASS
- Two-lane Checkpoint Gate: PASS
  - `25,651 passed`, `227 skipped`
  - statement coverage: `97.92%` (threshold `95.00%`)
  - branch coverage: `96.09%` (threshold `94.00%`)
  - duration: `2077.924s`
  - contract validation: `298` schemas, `325` examples, `262` negative
    examples, and `10` OpenAPI documents
  - Golden Journey transition audit: `10` registered, `1` enforced, no
    findings
  - demo/product dependency audit: `963` product files, `6` wrappers, all
    `7/7` edges admitted, no findings
  - evidence: `reports/quality/checkpoint-latest.json` and
    `reports/quality/checkpoint.coverage.json`

## Next Boundary

With the second Checkpoint Gate passed, `W80-CA00W-B.8` may add temporal
intent classification, ambiguity/clarification handling, Stage A evidence
binding, and Korean-default IA result publication. It must use these installed
capabilities rather than introducing direct EOS business calls.
