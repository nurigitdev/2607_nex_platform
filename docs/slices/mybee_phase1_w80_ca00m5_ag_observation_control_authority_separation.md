# W80-CA00M.5 AG Observation and Control Authority Separation

## Status

IMPLEMENTED / NEX-AG SLICE GATE PASSED

## Product Boundary

- AG operational routes now resolve an explicit authority class instead of
  sharing the historical generic administrator admission path.
- Platform observation, Platform control, and Tenant observation are distinct
  authorities. One authority does not imply another.
- Service automation remains admitted through `service:call`; browser and
  federated human requests require the corresponding human authority scope.
- The legacy `admin` role is temporarily compatible only with read-only
  observation. It cannot authorize alert acknowledgement or suppression.

## Runtime Scope Compatibility

The controlled design retains semantic scope names such as
`platform:operations:observe`. OA's signed-token compatibility decision from
W80-CA00M.2 serializes these at runtime as:

- `platform.operations:observe`
- `platform.operations:control`
- `tenant.operations:observe`

AG runtime admission and the canonical OpenAPI document use the runtime
spelling. The semantic authority identity is unchanged.

## Implementation

- Added a centralized AG operational authority taxonomy and route policy for
  readiness, provider readiness, observability projections, and alert
  mutations.
- Extended direct and federated operator admission with explicit scope,
  optional role, and observe-only legacy compatibility inputs.
- Rebound readiness and Platform observability routes to the scoped guard.
- Preserved signed service-token automation without allowing service scopes to
  be reused as browser authority.
- Extended the S128 signed-token adoption smoke so generic dual-admin modules
  and scoped operational-authority modules are audited separately.
- Updated the AG OpenAPI contract with authority class, service scope, human
  scope, and legacy compatibility metadata.

No database migration was required.

## Verification

- Focused authority, readiness, observability, federation, and service-token
  regression: `65 passed`.
- NeX-AG Slice Gate: `2592 passed`.
- Statement coverage: `99.06%`, above the previous `98.95%` baseline.
- Branch coverage: `97.08%`, above the previous `96.65%` baseline.
- Contract validation: `281` schemas, `322` examples, `260` negative examples,
  and `10` OpenAPI documents passed.
- Golden-journey transition audit and demo/product dependency audit passed.
- Ruff and `git diff --check` passed.

W80-CA00M.6 may now consume `tenant.operations:observe` for a bounded
Tenant-safe projection. Platform-only readiness and raw observability routes
remain inaccessible to that scope.
