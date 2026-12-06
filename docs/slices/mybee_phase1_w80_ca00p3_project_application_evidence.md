# W80-CA00P.3: Overview and Immutable Attachment Manifest

## Objective

Bind bounded Project overview text and owner-private attachment evidence to the
exact immutable Project application revision without exposing object references
or internal Project UUIDs to the browser.

## Implemented Boundary

- EOS stores `overview` and the exact attachment manifest in the existing
  append-only `eos_project_app_revision.payload_json`; both participate in the
  revision request hash.
- A Project application must first be saved as DRAFT. AE then derives an opaque
  attachment binding from Tenant and Project request code, uploads bytes through
  the existing private object-storage gateway, and locks the manifest.
- AE admits a manifest only when its persisted batch is `LOCKED`, its Tenant and
  owner match the authenticated browser principal, and its exact persisted
  semantics match the submitted manifest.
- EOS independently validates the manifest digest, totals, Tenant, owner, and
  deterministic Project-request binding.
- submitted applications cannot append another revision; locked attachment
  items cannot be changed or removed.
- Browser projections expose display metadata and hashes only. Private
  `object_ref` and `object_version_ref` values remain service-private.

## Storage Decision

No migration or second attachment aggregate was introduced. The existing
owner-scoped AE private attachment batch/item persistence and RustFS/S3 gateway
already provide the required immutable bytes, digest, scan state, and manifest
lock. Their historical physical names contain `voucher`; Project application
routes are product-specific aliases over that proven storage boundary. A future
physical-name migration is not required for correctness and is deliberately
outside this Slice.

## Verification

- focused EOS/AE/attachment regression: `64 passed`, `1 skipped`;
- Project overview and manifest change the revision request hash;
- malformed totals and manifest hash tampering fail closed;
- cross-owner Project batch lookup returns not found;
- submitted revision and locked private object mutation are rejected;
- Python Ruff and AE OpenAPI YAML validation pass;
- AE API Slice Gate: pass, product statement `96.87%`, branch `94.56%`;
- EOS Slice Gate: `2768 passed`, `78 skipped`, statement `96.69%`, branch
  `94.59%`;
- contract validation: pass (`281` schemas, `322` examples, `260` negative
  examples, `10` OpenAPI documents).
