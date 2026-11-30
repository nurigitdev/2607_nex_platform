# W80-CA00K.4 Owner-Scoped Project Facade and My Projects View

## Status

COMPLETE

## Boundary

- EOS `PROJECT.PROJECT.LIST` now accepts the explicit
  `membership_scope=MEMBER_OF` projection.
- This projection always joins the authenticated subject's ACTIVE
  `eos_project_member` row, including when the caller has Project administrator
  scope.
- The existing unscoped administrator list remains compatible and is not used
  by the owner-facing UI.
- AE exposes `GET /api/v1/projects` through authenticated browser identity and
  a signed `nex-ae-api -> nex-eos` service call.
- AE validates the EOS response and returns only the bounded
  `ae_owner_project_list.v1` projection.
- AE Web calls only the same-origin facade and renders a read-only `내 Project`
  view with Project Code as its primary user-facing identity.
- No migration, Project mutation, membership mutation, PA control, or
  browser-side authorization inference was added.

## Fail-Closed Rules

- Browser-supplied tenant and subject authority are not accepted.
- Missing/inactive membership is filtered inside the EOS query.
- Cross-tenant records, malformed UUID/status/role/purpose/date/currency data,
  dependency failure, and malformed upstream payloads are rejected.
- Approval evidence, authorization synchronization details, request codes, and
  other internal fields are not projected to Web.
- The UI contains no Project create, edit, membership, lifecycle, or agent
  controls.

## Verification

- EOS and AE focused regression: `27 passed`.
- AE Web Project client/page focused tests: `5 passed`.
- AE Web React regression: `42 files, 194 tests passed`.
- TypeScript typecheck: passed.
- Vite production build: passed; existing non-blocking bundle-size and
  module-directive warnings remain unchanged.
- Python Ruff checks: passed for changed code.

W80-CA00K.5 owns actual PostgreSQL, authenticated Playwright evidence,
zero-residue verification, and the Repository Full Gate.
