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

## Verification

- focused coordinator, image-staging, and OCI tests: `19 passed`;
- direct Registry `v9` Product/Allocation admission: `PASS`;
- AE Slice Gate: `7,924 passed`, `58 skipped`;
- statement coverage: `96.39%` against `95.00%`;
- branch coverage: `94.32%` against `94.00%`;
- contract validation: `292` schemas, `325` examples, `262` negative
  examples, and `10` OpenAPI documents;
- active Compose/OCI references contain no Product `v8` or Allocation `v2`
  coordinator lock;
- prior immutable lock files remain present and byte-distinct from the new
  releases.

AE Gate evidence is recorded at
`reports/quality/w80-ca00v8a-ae-slice-gate.json`.

## Remaining Installed Acceptance

The Slice remains open until an exact-revision AE base/product image is built,
the canonical Compose AE API and Agent Runtime worker pass startup admission,
and the same TEST_MYBEE Live Journey is rerun with zero-residue cleanup.
