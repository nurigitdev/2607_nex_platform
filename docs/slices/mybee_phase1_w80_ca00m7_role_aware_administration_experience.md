# W80-CA00M.7 AE Web Role-Aware Administration Experience

## Status

IMPLEMENTED / NEX-AE-API SLICE GATE AND AE WEB REGRESSION PASSED

## Product Boundary

- Platform administration and Tenant administration are separate views and
  are admitted by server-issued OA scopes, not by a browser role label.
- The browser uses only the same-origin AE administration facade. It does not
  receive service credentials or call OA, AG, CX, or MO directly.
- Tenant administrators may manage users, authorization metadata, access
  history, and Tenant-safe operational projections only for their admitted
  Tenant.
- Platform lifecycle and shared operational authority remain unavailable to a
  Tenant administrator unless the independent Platform scope is present.
- Account removal is represented as suspension. Historical identity,
  membership, authorization, and audit records remain durable.

## Implementation

- Added the AE administration facade and OpenAPI routes for:
  - capability projection,
  - Platform Tenant provisioning and lifecycle,
  - Tenant user creation, update, and suspension/reactivation,
  - role/group administration and effective-authorization reads,
  - access-event reads,
  - Tenant-safe AG observability reads.
- Added actor-bound outbound authority calls:
  - OA receives the admitted Tenant and subject identity,
  - AG receives a bounded federated operator context with a session digest,
  - upstream transport and service-token failures are redacted and typed.
- Added Platform and Tenant administration navigation entries, protected
  routes, pages, and same-origin client adapters.
- Added user account, role/group, access-history, and privacy-safe service
  status workflows. Provider endpoint, model revision, credentials, object
  references, private content, and cross-Tenant totals are not projected.
- Preserved the additive AE OpenAPI `1.7.0` baseline and validated the new
  routes without changing existing contracts.

No database migration was required.

## Verification

- Administration facade focused tests: `10 passed`; the new module reached
  `100%` statement and branch coverage.
- NeX-AE-API Slice Gate: `7241 passed`, `57 skipped`, statement `96.39%`,
  branch `94.53%`.
- AE coverage ownership audit: product statement `96.97%`, product branch
  `94.80%`, ownership conflicts `0`.
- AE Web Node regression: `417 passed`.
- AE Web React regression: `204 passed` across `44` files.
- TypeScript typecheck, modern import audit, browser security audit, and Vite
  production build passed.
- Contract validation passed with `281` schemas, `322` examples, `260`
  negative examples, and `10` OpenAPI documents.

W80-CA00M.8 must now prove the complete Platform/Tenant administration
boundary with actual service databases, cross-Tenant denial, Playwright
evidence, and the two-lane checkpoint/full gate.
