# W80-CA00V.6 First Governed WRITE Activation

## Scope

The first W80 governed WRITE wave activates exactly one canonical operation:

- `FINANCE.VOUCHER_CANDIDATE.CREATE_V2`

The existing AE Runtime worker invokes a typed EOS adapter and the existing EOS
VoucherCandidate handler remains the authoritative mutation boundary. No new
process, worker, queue, database table, or migration was added. Remote model
providers are not required for this deterministic operation.

## Product Boundary

- the NSL Skill accepts a typed, hash-bound VoucherCandidate command;
- fresh OA action `finance:voucher-candidate:create` is required before owner
  mutation;
- tenant, preparer, and Project authority lineage must match the persisted AE
  execution context;
- v2 commands and spend-bound v3 commands share the same canonical owner
  operation;
- EOS owns idempotency, durable candidate/revision creation, and outbox
  publication;
- an unobserved POST response is reconciled by one exact replay with the same
  business operation, idempotency key, and payload hash;
- AE performs an authoritative GET after mutation and verifies tenant, company,
  Project, preparer, approval document, revision, business operation, and owner
  hashes before marking the NSL binding terminal;
- malformed input, missing scope, authority drift, hash drift, cross-Tenant
  projection, owner rejection, and malformed owner response fail closed.

## Immutable Release Promotion

- signed package: `mybee-m1-d04-d12-governed-write.v8.nsp`
- package hash:
  `sha256:191fb557c7aec9f5d5e7288ba34e41582d3c53150a58f5207e72f975a39ec0a0`
- signed release hash:
  `sha256:985513e24c45f187390f71644d56d66b83c22e894317a4150edf1d40e7f34231`
- signed checkpoint: `ae-mybee-m1-signed-skill-checkpoint.v8.json`
- product registry: `ae-product-capability-registry.mybee-m1.v9.json`
- runtime admission/activation: `v9`
- tool catalog: `v6`
- operation admission:
  `w80_ca00v_voucher_candidate_write_operation_admission.v1.json`
- runtime admission hash:
  `sha256:c9e69ea76d8e9489074cf78fdb83c9c9c9a5ef5eaf6bb06e7a3987fdac7eacf6`
- activation hash:
  `sha256:030c07b44d9429d31cb6f9e5676ee5132806429ae2cad82d56dbb0dfd6226291`
- rollback receipt:
  `ae-mybee-w80-ca00v6-write-wave-rollback.v1.json`

The runtime-selectable capability set grows from ten to eleven. Historical
v4/v5/v7 releases remain byte-for-byte reproducible. Private Ed25519 signing
material remained under `/tmp` and was not persisted in the repository.

## Deployment Reconciliation

The canonical Compose profile, AE Runtime image, and generic Python service
image now select the v8 package and v9 admission/activation/registry as one
release set. Gate execution detected and corrected a stale OCI package path
that paired the v8 checkpoint with the v7 package. Current-installation and
image acceptance tests now fail if that cross-version pairing returns.

## Verification

- focused v4/v5/v6 release, adapter, runtime, authority, and deployment
  regression: `84 passed`;
- focused `.6` tests: `67 passed`;
- historical/current installation reconciliation regression: `332 passed`,
  `1 skipped`;
- actual `nex_eos_test` PostgreSQL candidate immutability and zero-residue smoke:
  `1 passed`;
- contract validation: `292` schemas, `325` examples, `262` negative examples,
  and `10` OpenAPI documents;
- EOS Slice Gate: `3,280 passed`, `89 skipped`; statement coverage `96.73%`,
  branch coverage `94.56%`;
- AE Slice Gate: `7,889 passed`, `58 skipped`; statement coverage `96.29%`,
  branch coverage `94.16%`;
- AE ownership report: `220` modules, `127` active imports, product coverage
  `96.82%` statement / `94.41%` branch, no ownership conflicts;
- v4, v5, and v6 release/runtime builders reproduced every checked-in digest;
- operation inventory passed with `19` canonical tools, `11` active
  capabilities, and no issues;
- product runtime deployment and demo/product dependency audits passed with no
  findings.

The Starlette/httpx and SQLite datetime deprecation warnings remain
non-blocking and are covered by the existing compatibility backlog.

## Exit Decision

W80-CA00V.6 is complete. `FINANCE.VOUCHER_CANDIDATE.CREATE_V2` is signed,
admitted, runtime-selectable, owner-authoritative, exact-replay reconciled, and
read-after-write verified. W80-CA00V.7 may now prove that menu/API and Agent/NSL
entry paths converge on the same canonical owner-service command and receipt
semantics without adding a second business implementation.
