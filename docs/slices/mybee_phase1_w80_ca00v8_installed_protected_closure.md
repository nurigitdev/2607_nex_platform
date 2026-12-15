# W80-CA00V.8 Installed Protected Closure and As-Built Freeze

## Scope

This Slice closes W80-CA00V against the installed product boundary. It proves
that the operation inventory, owner-handler convergence, boundary guards, two
READ waves, first governed WRITE, and menu/Agent semantic equivalence are
packaged and admitted without introducing a new service, process, worker,
queue, daemon, database table, or migration.

The installed release remains composed from the existing AE Agent Runtime,
WC coordination workers, EOS API and transaction handlers, and owner-service
outbox publishers. Remote model providers are not required for this
deterministic installation and replay boundary.

## Frozen Installed Release

- active runtime profile: `VERIFIED_PRODUCT_RELEASE`;
- activation state: `ACTIVE_GENERALIZED`;
- signed release:
  `nex-mybee-m1-d04-d12-governed-write-checkpoint-v8`;
- active registry:
  `deployment/environments/ae-product-capability-registry.mybee-m1.v9.json`;
- active admission:
  `deployment/locks/ae-mybee-m1-runtime-admission.v9.json`;
- active activation:
  `deployment/locks/ae-mybee-m1-runtime-activation.v9.json`;
- rollback receipt:
  `deployment/locks/ae-mybee-w80-ca00v6-write-wave-rollback.v1.json`;
- runtime-selectable capabilities: `11`.

The active capability set is:

1. `FINANCE.COST_ALLOCATION.RUN`
2. `FINANCE.COST_ALLOCATION.VERIFY`
3. `FINANCE.FX_RATE.HISTORY`
4. `FINANCE.FX_RATE.RESOLVE`
5. `FINANCE.PROJECT_PNL.GET`
6. `FINANCE.PROJECT_PNL.RECONCILE`
7. `FINANCE.VOUCHER.APPROVE_AND_POST`
8. `FINANCE.VOUCHER_CANDIDATE.CREATE_V2`
9. `PROJECT.BUSINESS_READINESS.GET`
10. `PROJECT.WORK_ASSIGNMENT.LIST`
11. `PROJECT.WORK_CODE_SET.GET`

## Installed Evidence

The current canonical OCI release set was built from source revision
`0ffdffe24ba5cb9c908426271d681d9b7f106d40`:

- nine OCI artifacts were built as one complete release set;
- all runtime images retain the non-root user `65532:65532`;
- the release-set digest is
  `sha256:f390f5e3e60c8921ad6c35690c040e40576e78972f52923b9df19d0b88774573`;
- registry push was not performed and no secret was included;
- the canonical Compose render contains `18` services, `21` installed
  processes, and `9` images;
- the product AE image is
  `nex-platform-canonical/nex-ae-product-runtime:0ffdffe24ba5-ca00v8`;
- the product AE image ID is
  `sha256:94127767eaeedf9375dfb04481d444794c47c8fbc8b9ce117447ac4c6bf49bba`;
- its release evidence hash is
  `sha256:d953c3cc746e4ac185a766f28f5295819f8108c0c85af2b4e895b78a2af3ecfc`.

Evidence is recorded in:

- `reports/deployment/canonical-platform-oci-image-build.json`;
- `reports/deployment/canonical-platform-compose-render.json`; and
- `reports/deployment/canonical-platform-ae-runtime-image.json`.

The actual `nex_eos_test` PostgreSQL restart/replay smoke proved that an
identical `FINANCE.VOUCHER_CANDIDATE.CREATE_V2` command returns the same
candidate and revision after repository reconstruction without duplicate
candidate, revision, or outbox rows. Cleanup returned the test database to
zero Slice residue.

## Exact-Head Repository Gate

The final Full Gate ran against exact revision
`04e441e73c1a133a6ee255583bd2df6e5bc05774` with run ID
`w80-ca00v8-20261216-r7` and exited successfully.

- owned test inventory: `2,000` files, exact-once ownership;
- full-test phase: `PASS` in `3016.686` seconds;
- statement coverage: `96.0037%` against `96.00%`;
- branch coverage: `94.4699%` against `94.00%`;
- product-code coverage: statement `97.9975%`, branch `96.2271%`;
- contract validation: `292` schemas, `325` examples, `262` negative
  examples, and `10` OpenAPI documents;
- Web tests: `250 passed`, typecheck passed, production cutover build passed;
- all owner lanes, serial integration, repository-concurrent, and
  repository-protected lanes passed.

The coverage hardening added fail-closed tests for malformed arguments,
service-token failures, timeout/network failures, malformed owner responses,
lineage drift, Compose release-set incompleteness, and canonical topology
drift. No quality threshold was reduced.

Primary evidence is recorded in:

- `reports/quality/parallel/w80-ca00v8-20261216-r7/full-test-phase.json`;
- `reports/quality/parallel/w80-ca00v8-20261216-r7/owner-lanes.json`;
- `reports/quality/parallel/w80-ca00v8-20261216-r7/post-owner-parallel.json`;
- `reports/coverage/w80-ca00v8-20261216-r7/coverage.json`; and
- `reports/coverage/w80-ca00v8-20261216-r7/coverage-hotspots.json`.

The existing Vite bundle-size warning and Starlette/httpx deprecation warning
remain non-blocking and stay in the existing compatibility/performance
backlog. Historical live and PostgreSQL smoke scripts that require explicit
environment opt-in remained skipped by policy; the CA00V installed package,
Compose, EOS replay, and deterministic protected boundaries were executed
directly.

## Exit Decision

W80-CA00V.8 is complete. W80-CA00V is closed as an installed As-Built
baseline with eleven active capabilities, one authoritative owner-service
handler per operation, shared menu/Agent semantics, signed release and
rollback evidence, restart-safe replay, exact-head Full Gate coverage, and no
new process topology or database migration.
