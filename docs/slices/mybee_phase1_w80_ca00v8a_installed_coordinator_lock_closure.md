# W80-CA00V.8A Installed Product Coordinator Activation Lock and Startup Admission Closure

## Scope

This corrective Slice closes an installed-runtime drift found while starting
the post-CA00V TEST_MYBEE Live Journey. The canonical Compose and OCI profiles
selected Product Capability Registry `v9`, while the installed Product
Coordinator activation and rollback locks remained bound to Registry `v6`.
The focused source test used the same historical registry and therefore did
not expose the installed mismatch.

The correction changes no business behavior, process topology, queue, table,
or migration. It promotes immutable deployment evidence and makes the image
build execute the same fail-closed coordinator admission used at startup.

## Immutable Promotion

- Product Coordinator activation and rollback `v8` remain unchanged as
  historical evidence.
- Product Coordinator activation and rollback `v9` are bound to
  `ae-product-capability-registry.mybee-m1.v9.json`.
- Accounting Allocation Coordinator activation and rollback `v3` are promoted
  against the same registry. This dependent promotion prevents startup from
  failing at the next coordinator admission after the Product Coordinator is
  admitted.
- The canonical lock builder accepts an explicit registry and release version;
  its default is the installed Registry `v9`, not historical Registry `v6`.

## Installed Boundary

The following active paths select Product Coordinator `v9`, Allocation
Coordinator `v3`, and Capability Registry `v9` as one exact set:

- canonical Compose `nex-ae-api`;
- canonical Compose `nex-ae-agent-runtime-worker`;
- owner-scoped AE product OCI image;
- generic Python service AE product target; and
- canonical AE product-image staging inventory.

Both AE product image definitions execute Product and Allocation Coordinator
admission during image construction. A drifted lock can no longer pass image
packaging and fail only when the installed API imports its runtime.

The exact image build exposed and closed two additional installed-only gaps:

- the owner-scoped AE OCI context now carries the current Registry `v9`,
  runtime admission/activation, coordinator locks, package, catalog, Skill,
  and configuration inventory rather than the historical subset; and
- startup admission accepts the typed
  `ae.verified_product_runtime_rollback.v1` receipt used by runtime activation
  `v9`. It verifies the rollback admission and activation artifacts, their
  content hashes, their lineage, and the no-database/no-topology rollback
  boundary. The historical generalized rollback receipt remains supported.

## Verification

- initial focused coordinator, image-staging, and OCI tests: `19 passed`;
- versioned rollback admission regression: `119 passed`, `1 skipped`;
- direct Registry `v9` Product/Allocation admission: `PASS`;
- final AE Slice Gate: `7,932 passed`, `58 skipped`;
- statement coverage: `96.39%` against `95.00%`;
- branch coverage: `94.33%` against `94.00%`;
- contract validation: `292` schemas, `325` examples, `262` negative
  examples, and `10` OpenAPI documents;
- active Compose/OCI references contain no Product `v8` or Allocation `v2`
  coordinator lock;
- prior immutable lock files remain present and byte-distinct from the new
  releases;
- exact-head 9-image OCI release: `PASS`, source revision
  `c181e469ed1ae834fc4d29da56b9692ad898f237`, release-set digest
  `sha256:023bcc922ee9f0d27fe37593ea75a6861d81bea5873517d02a4d04b6187541ca`;
- exact-head AE product image: `PASS`, non-root `65532:65532`, image ID
  `sha256:6ad29f1cb38d42e2a116f4c330b765616c9304315163e49eff65e5ab276d5009`;
- canonical Compose startup: AE API, Agent Runtime worker, WC workers, EOS
  publisher, and AE Web admitted and healthy; and
- TEST_MYBEE Q1-Q8 installed Live Journey: every stage `PASSED`, actual
  PostgreSQL/Playwright/remote generation `true`, migration inventory `245`,
  screenshots `71`, and zero-residue cleanup `true`.

Evidence is recorded at:

- `reports/quality/w80-ca00v8a-rollback-admission-ae-slice-gate.json`;
- `reports/deployment/w80-ca00v8a-c181e469-canonical-platform-oci-image-build.json`;
- `reports/deployment/w80-ca00v8a-c181e469-ae-product-runtime-image.json`;
- `reports/deployment/mybee-w80-ca00q8-operational-closure.json`; and
- `reports/mybee/w80-ca00q7a-project-pnl/`.

## Closure

`W80-CA00V.8A` is `CLOSED`. The installed test and product image now consume
the same Registry `v9`, runtime lock, Product/Allocation coordinator lock, and
rollback lineage. No new business behavior, process, queue, table, or database
migration was introduced.
