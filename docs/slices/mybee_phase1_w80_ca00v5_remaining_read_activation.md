# W80-CA00V.5 Remaining Canonical READ Activation

## Scope

The second provider-independent READ wave activates the three operations that
were deferred by W80-CA00V.4:

- `FINANCE.COST_ALLOCATION.VERIFY`
- `FINANCE.FX_RATE.RESOLVE`
- `FINANCE.FX_RATE.HISTORY`

The existing AE Runtime worker invokes typed EOS adapters. EOS remains the
authoritative owner of allocation verification and FX observations. No process,
worker, queue, image, or database migration was added.

## Authority And Privacy Boundary

- allocation verification requires fresh OA action
  `finance:allocation:verify` for the supplied subject;
- FX resolve and history retain the existing `finance:fx:read` owner-service
  authorization boundary;
- AE validates tenant, company, query lineage, and owner-generated result hashes
  before accepting a response;
- inactive subjects, missing scope, revision drift, cross-Tenant/company data,
  malformed responses, transport failure, and authority-source failure all fail
  closed;
- tenant, company, subject, batch, currency, and date values are supplied at
  runtime and are not embedded in the package or product registry.

## Immutable Release Promotion

- signed package: `mybee-m1-d04-d12-read-wave.v7.nsp`
- package hash:
  `sha256:c61a3bae22eda2aec84c50769b3160f897fb8e15bee4e2d4630e5e67d77d04dd`
- signed release hash:
  `sha256:d8351c41445c86ff4438efa6c06364b472e6a6fc9e177ed977f51e04dde71da5`
- signed checkpoint: `ae-mybee-m1-signed-skill-checkpoint.v7.json`
- product registry: `ae-product-capability-registry.mybee-m1.v8.json`
- runtime admission/activation: `v8`
- tool catalog: `v5`
- operation admission:
  `w80_ca00v_remaining_read_operation_admission.v1.json`
- activation hash:
  `sha256:b745888b974b138f6733c13be50ff5a402576be6ad7c0d2e2cf0a3eb13675c4d`
- rollback target: W80-CA00V.4 runtime admission/activation `v7`, with no
  database rollback or topology change required.

The runtime-selectable capability set grows from seven to ten. Private Ed25519
signing material was kept under `/tmp` and was not persisted in the repository.
Remote model providers are not required for these deterministic READ operations.

## Verification

- focused adapter, authority, contract, release, and deployment regression:
  `123 passed`, `2 skipped`;
- focused remaining-READ and historical-release compatibility regression:
  `71 passed`;
- affected deployment/current-installation regression: `201 passed`;
- actual `nex_eos_test` PostgreSQL allocation/FX protected smoke: `48 passed`;
- EOS Slice Gate: `3,280 passed`, `89 skipped`; statement coverage `96.73%`,
  branch coverage `94.56%`;
- AE Slice Gate: `7,822 passed`, `58 skipped`; statement coverage `96.29%`,
  branch coverage `94.16%`;
- AE ownership report: `219` modules, `126` active imports, product coverage
  `96.83%` statement / `94.41%` branch, no ownership conflicts;
- contract validation: `288` schemas, `325` examples, `262` negative examples,
  and `10` OpenAPI documents;
- release and runtime builders reproduced the checked-in package and lock hashes
  exactly;
- Golden Journey transition and demo/product dependency audits passed with no
  findings.

The Starlette/httpx and SQLite datetime deprecation warnings are non-blocking
and remain covered by the existing compatibility backlog.

## Exit Decision

W80-CA00V.5 is complete. The three remaining canonical READ operations are
signed, admitted, runtime-selectable, owner-authoritative, hash-bound, and
cross-Tenant fail-closed. W80-CA00V.6 may select the first governed WRITE wave
from the source-frozen W80-CA00V.1 inventory. Every WRITE remains inactive until
its idempotency, evidence, verification, UNKNOWN reconciliation, and rollback
contracts pass independently.
