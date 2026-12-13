# W80-CA00U.1: Q1-Q8 Productization Inventory and Source Admission

## Status

- State: CLOSED
- Date: 2026-12-14
- Database migration: none
- Product API or runtime change: none
- Business-state mutation: none
- Remote provider: not required
- Next Slice: `W80-CA00U.2`

## Source-Backed Inventory

The reusable `TEST_MYBEE_001..008` runners, the installed
`W80-CA00S.8B.7` closure, and the focused `W80-CA00T.7` UI acceptance are now
admitted through one machine-readable source audit.

The inventory inspects:

- Python and browser runner existence;
- Playwright route interception;
- statically recoverable SQL passed to database execution calls;
- direct product repository imports from harness code;
- canonical Compose and AE runtime environment residue;
- the recursive active AE import graph against the existing Golden A
  quarantine manifest; and
- historical compatibility files named in the canonical AE image build
  context.

## Evidence Classification

- `TEST_MYBEE_001..008` and `W80-CA00S.8B.7` are Class A installed-product
  candidates.
- `W80-CA00T.7` is Class B focused UI evidence because its browser harness
  intercepts `**/ae-api/**` and fulfills fixed projections.
- Class B evidence remains useful for layout and interaction regression but
  cannot satisfy persistence, authority, restart, or installed acceptance.
- Synthetic profile values, attachments, and receipts remain input-only test
  data. They cannot select authority or implement product behavior.

## Findings

The admitted Class A source contains no browser route interception, direct SQL
mutation, or direct product repository import. Harness database access is
read-only evidence. The canonical Compose and AE runtime Containerfile contain
no `NEX_P8_DEMO_*` or `NEX_AE_DEMO_*` environment profile.

The existing recursive AE import guard continues to exclude five Golden A
historical source modules from the 125-module active runtime graph. The
canonical AE image builder still includes the historical compatibility file
`ae-product-capability-registry.mybee-m1.v1.json` and retains the
`P8DemoAeImageBuildError` and `build_p8_demo_ae_runtime_image` symbol aliases.
These are not active capability selection and do not block this inventory
Slice, but are explicitly deferred to the OCI/package closure in
`W80-CA00U.10`. No fixture path is selected into the canonical AE product image
context.

## Productization Decision

1. Product mutation remains limited to Web or public protected AE facade.
2. SQL in the journey harness remains read-only evidence.
3. Mocked Playwright remains Class B and is excluded from the installed screen
   manifest.
4. Existing Golden A/P8 history stays readable but cannot enter the active
   import graph or new-work capability selection.
5. Historical package candidates must be removed or explicitly justified by
   `W80-CA00U.10`; inventory classification is not final package admission.
6. `W80-CA00U.2` may now define the protected Live Profile v2 without changing
   product runtime or database schema.

## Verification

- Source inventory: PASS, Class A `9`, Class B `1`, issues `0`.
- Admission checks: `8/8` PASS.
- Active AE import graph: `125` modules, historical conflicts `0`.
- Historical package candidates: `1`, classified and deferred to
  `W80-CA00U.10`.
- New inventory unit tests: `8 passed`.
- Focused CA00Q.0, CA00T.7, and CA00U.1 regression: `32 passed`.
- Inventory tool coverage: statement `100%`, branch `100%`.
- Ruff: PASS.
- `git diff --check`: PASS.

Evidence report:
`reports/deployment/mybee-w80-ca00u1-source-inventory.json`.

## Closure

W80-CA00U.1 is CLOSED. The current journey evidence classes and fixture
boundaries are now machine-readable and fail closed. W80-CA00U.2 may proceed
with the protected Live Profile v2 contract; no product runtime, database, or
provider change is required by this Slice.
