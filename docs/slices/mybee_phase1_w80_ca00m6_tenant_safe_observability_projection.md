# W80-CA00M.6 MO/CX/Service Tenant-Safe Observability Projection

## Status

IMPLEMENTED / NEX-CX AND NEX-AG SLICE GATES PASSED

## Product Boundary

- CX is the authority for Tenant-attributed content storage, index, and
  processing summaries.
- MO remains the authority for provider telemetry. AG exposes only coarse
  capability availability because provider identity, model revision,
  deployment, endpoint, latency, and request totals are Platform-shared
  operational data.
- AG composes the two authorities into an owner-safe Tenant projection. A
  human caller must hold `tenant.operations:observe`, and its admitted Tenant
  must match the requested Tenant.
- Signed service automation is retained, while direct and federated human
  requests remain tenant-bound and fail closed.

## Implementation

- Added CX `GET /internal/v1/tenant-observability/{tenant_id}`. The route is
  limited to the AG service with `service:call` and `operations:read`.
- Reused existing CX tables to aggregate active content bytes, READY index
  counts, chunk counts, and failed processing counts. No private payload,
  object reference, owner identity, filename, or cross-Tenant total is
  returned.
- Added AG `GET /admin/v1/observability/tenants/{tenant_id}` and an outbound
  CX client with bounded signed-token resolution and redacted typed failures.
- Reduced MO telemetry to capability-level
  `AVAILABLE`/`DEGRADED`/`UNAVAILABLE`/`NOT_OBSERVED` states. Model and
  infrastructure details are deliberately discarded before projection.
- Extended AG operational admission with an optional target-Tenant binding
  for both direct and federated operators.
- Added source attribution and privacy flags to make TENANT versus
  PLATFORM_SHARED provenance machine-readable.
- Extended the signed-token adoption audit so the new outbound and
  operationally guarded AG module is part of the canonical inventory.

No database migration was required.

## Verification

- Focused AG projection, authority, HTTP failure, and signed-token regression:
  `18 passed`; the new AG projection module reached `100%` statement and
  branch coverage.
- NeX-CX Slice Gate: `3428 passed`, statement `99.29%`, branch `98.50%`.
- NeX-AG Slice Gate: `2602 passed`, statement `99.07%`, branch `97.11%`.
- Contract validation passed with `281` schemas, `322` examples, `260`
  negative examples, and `10` OpenAPI documents.
- Golden-journey transition and demo/product dependency audits passed.

W80-CA00M.7 may now consume this bounded projection from an authenticated,
role-aware administration UI without exposing Platform-control operations or
raw service telemetry to Tenant administrators.
