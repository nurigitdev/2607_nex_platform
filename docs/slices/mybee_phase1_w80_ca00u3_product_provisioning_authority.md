# W80-CA00U.3 Product Provisioning and Authority Foundation Reconciliation

## Status

- Status: IMPLEMENTED / PROTECTED GATE PENDING
- Parent: `W80-CA00U`
- Journey: `TEST_MYBEE_001`
- Compatibility source: `W80-CA00Q.1`
- Next Slice: `W80-CA00U.4`

## Objective

Reconcile the installed Tenant, organization, employee, credential, and
authority provisioning journey with the CA00U v2 protected profile. Product
state mutation must cross the Web or a protected public service API; an
acceptance runner may not instantiate a service repository to seed state.

## Source Finding

The Q1 and Q2 installed runners called
`run_mybee_w80_ca00m9_installed_administration._seed_platform_administrator`.
That helper instantiated OA repositories against the database. The browser
journey was otherwise product-facing, so the indirect seed call was the only
mutation-boundary violation found in the admitted Q1 path.

The W80-CA00U.1 scanner originally detected direct SQL and direct repository
imports but could not detect calls to known database-seed helpers. Its contract
now also fails Class A admission when a runner invokes a forbidden indirect
seed helper.

## Implementation

### Protected installation bootstrap

Q1 and Q2 now compose the existing OA APIs in this order:

1. `POST /internal/v1/auth/local-credentials/ensure`
2. `POST /internal/v1/identity/memberships/ensure`
3. `POST /internal/v1/admin/platform-grants/bootstrap`

The signed `nex-ae-api -> nex-oa` service token requests only the canonical
scopes required by these calls and the following Tenant credential activation:

- `service:call`
- `identity:bootstrap:write`
- `tenant:identity:admin`

Each bootstrap call is repeated with the same request. Transport request and
trace identifiers are excluded from the comparison; the remaining response
must be semantically identical. The runner stores only receipt hashes and a
redacted bootstrap projection.

### Live Profile v2

`TEST_MYBEE_001` now requires
`mybee_product_live_profile.v2`. A v1 profile remains readable by the shared
admission library but cannot start this CA00U-reconciled journey.

### Authority evidence

The installed journey retains the browser verification of current effective
OA scopes and adds PostgreSQL evidence that every provisioned active Tenant
membership has a non-empty authority scope set. Subject, credential,
membership, login-audit, organization, employee, and leadership invariants
remain enforced before and after restart.

## Productization Decisions

- No service DB migration or new table was added.
- No new bootstrap endpoint was added.
- No Tenant, Project, actor count, or business value was introduced into
  product code.
- The initial password is accepted only as protected input and is absent from
  reports and receipt hashes.
- Direct database `SELECT` remains admissible only for post-action evidence.
- Q1/Q2 product state changes now use Web or protected OA service APIs.

## Verification

- Focused Q1/Q2/inventory regression: `82 passed`.
- CA00U source inventory: PASS, Class A `9`, Class B `1`, issues `0`.
- Inventory scanner coverage: statement `100%`, branch `100%`.
- Q1 runner focused coverage: `87%`; all newly introduced bootstrap success,
  replay drift, redaction, and projection-type branches are exercised.
- Q2 pre-existing runner coverage remains partial in focused execution; its
  changed bootstrap composition is exercised by the Q2 orchestration test.
- Ruff: PASS.
- `git diff --check`: PASS.
- Product service source coverage: unchanged because no service product module
  was modified.
- The repository-private installed profile remains
  `mybee_product_live_profile.v1`; therefore the v2-only installed Compose,
  PostgreSQL, and Playwright gate has not been run and is not claimed here.

## Closure

`TEST_MYBEE_001` implementation is admitted on the v2 protected profile and no
longer relies on acceptance-only database mutation. The authority foundation
is created and replayed through canonical signed OA boundaries, and the
inventory gate will reject recurrence of the removed helper pattern. Closure
requires an admitted protected v2 profile and one installed OA/AE/EOS journey;
until that evidence exists, this Slice is not marked CLOSED.
