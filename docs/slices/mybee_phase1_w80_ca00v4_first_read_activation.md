# W80-CA00V.4 First Canonical READ Activation Wave

## Scope

The first provider-independent READ wave activates three frozen W70 operations
through signed NSL Skills and the existing AE Runtime worker:

- `FINANCE.PROJECT_PNL.GET`
- `PROJECT.BUSINESS_READINESS.GET`
- `PROJECT.WORK_ASSIGNMENT.LIST`

No API process, worker, queue, or database migration was added. The browser
continues to use the AE facade, while Agent execution resolves the signed Skill
and calls the existing EOS API and application-service handler.

## Product Boundaries

- EOS remains the owner of Project P&L, BusinessReady, and WorkAssignment state.
- AE validates typed/hash-bound input and output lineage but does not duplicate
  EOS business rules.
- OA actions remain `project:pnl:read`, `project:work-code:read`, and
  `project:work-assignment:read`.
- tenant, subject, Project, company, period, and correlation identifiers are
  supplied at runtime; no scenario, Project, or tenant value is embedded.
- missing owner-service configuration, malformed input, authorization denial,
  response lineage drift, timeout, and connection loss fail closed.

## Immutable Release Promotion

- signed package: `mybee-m1-d04-d12-read-wave.v6.nsp`
- signed checkpoint: `ae-mybee-m1-signed-skill-checkpoint.v6.json`
- product registry: `ae-product-capability-registry.mybee-m1.v7.json`
- runtime admission/activation: `v7`
- tool catalog: `v4`
- rollback target: the prior v5 signed release and v6 runtime admission
- private Ed25519 signing material was generated under `/tmp` and was not
  persisted in the repository.

The runtime-selectable capability set grows from four to seven. Remote model
providers are not required for these deterministic READ operations.

## Verification

- adapter and fail-closed focused tests: `6 passed`
- CA00V inventory, convergence, topology, adapter, and activation tests:
  `32 passed`
- EOS owner-handler regression: `74 passed`, `2 skipped`
- affected deployment and historical compatibility regression: `201 passed`,
  `1 skipped`
- GB2/current-installation deployment reconciliation regression: `69 passed`
- actual `nex_eos_test` PostgreSQL protected smoke for P&L, BusinessReady, and
  WorkAssignment persistence/immutability/zero-residue: `60 passed`
- AE Slice Gate: `7,813 passed`, `58 skipped`; statement coverage `96.32%`,
  branch coverage `94.24%`
- AE coverage ownership admission: `219` modules, `126` active imports,
  product coverage `96.86%` statement / `94.49%` branch, no conflicts
- AE and EOS database identities were confirmed as `nex_ae_test/nex_ae_user`
  and `nex_eos_test/nex_eos_user`.
- release and runtime builders reproduced the checked-in package and lock
  hashes exactly.

The Starlette/httpx deprecation warning remains non-blocking and is already in
the UI/runtime compatibility backlog.

## Deferred To W80-CA00V.5

- `FINANCE.COST_ALLOCATION.VERIFY`
- `FINANCE.FX_RATE.RESOLVE`
- `FINANCE.FX_RATE.HISTORY`

These operations require additional authority/privacy reconciliation or a
canonical typed success-response contract before runtime activation.
