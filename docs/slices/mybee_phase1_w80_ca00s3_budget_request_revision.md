# W80-CA00S.3 Budget Request, Immutable Revision, and Account Lines

## Status

- State: CLOSED
- Date: 2026-12-11
- EOS migration: `2568_eos_budget_request_revision`
- Remote provider: not required
- Next Slice: `W80-CA00S.4`

## Product Boundary

This Slice adds the pre-approval Budget request boundary. It reuses the annual
Budget Book and Project/Company/COA authorities introduced before it and does
not create a Budget-specific queue, approval engine, or posting authority.

The request aggregate owns mutable lifecycle pointers only. Every business
revision and Account allocation line is append-only and immutable. The product
contract supports:

- `INITIAL`, `INCREASE`, `DECREASE`, `TRANSFER`, and `POLICY_CHANGE` requests;
- explicit `MOTHER_DIRECT`, `CHILD_PROJECT`, and `UNALLOCATED_POOL` targets;
- exact active Budget Book revision and effective fiscal-year admission;
- server-side Project hierarchy, Company binding, and COA Account resolution;
- paired current Budget/binding identities and expected versions when supplied;
- immutable attachment manifests and domain-separated semantic hashes;
- owner-only correction and explicit submit; and
- exact replay and restart-safe reconstruction.

Approval case creation, WC routing, final decisions, and activation of approved
`eos_budget` or Project Budget binding revisions remain in `W80-CA00S.4`.

## Implementation

- Added `eos_budget_request`, `eos_budget_request_revision`, and
  `eos_budget_request_line` through migration `2568`.
- Added database triggers preventing revision/line mutation and request identity
  mutation or deletion.
- Added EOS repository, service, API, dependency composition, app registration,
  exports, and OpenAPI operations:
  - `FINANCE.BUDGET_REQUEST.CREATE`
  - `FINANCE.BUDGET_REQUEST.REVISE`
  - `FINANCE.BUDGET_REQUEST.SUBMIT`
  - `FINANCE.BUDGET_REQUEST.GET`
  - `FINANCE.BUDGET_REQUEST.LIST`
- Preserved nullable revision bindings as JSON `null` rather than stringifying
  them.
- Kept every PostgreSQL table, constraint, index, and trigger identifier within
  the 63-byte limit.

## Fail-Closed Coverage

Tests cover immutable identity conflicts, stale revision and submit, submitted
replay mismatch, owner mismatch, terminal-state mutation, missing/inactive or
out-of-year Budget Books, unchanged policy, invalid policy lines, direction and
transfer-balance errors, wrong Mother/child partition, missing Project, Company
binding, or COA Account, incomplete revision pairs, malformed/duplicate
attachments, invalid scalar/date/money/hash fields, inactive or unavailable OA,
service dependency absence, admission denial, path mismatch, malformed API
payloads, exact replay, and restart reconstruction.

No Tenant, Company, Project, Account, year, amount, ratio, or scenario fixture
is present in product code. Test values remain isolated in the test harness.

## Verification

- focused Budget request, Budget Book, historical Budget regression: PASS;
- focused new-module coverage: statement/branch aggregate `97%`;
- `budget_request_api.py`: `100%`;
- `budget_requests.py`: `96%`;
- EOS Slice Gate: `2,978 passed`, `81 skipped`;
- statement coverage: `96.71%`;
- branch coverage: `94.72%`, above the `.2` baseline of `94.64%`;
- contract validation: PASS (`284` schemas, `324` examples, `261` negative
  examples, `10` OpenAPI documents);
- Golden Journey transition audit: PASS;
- product dependency audit: PASS;
- evidence: `reports/quality/w80-ca00s3-eos-slice-gate.json`;
- `ruff`, Python compilation, migration identifier audit, and
  `git diff --check`: PASS.

The actual EOS/WC/OA PostgreSQL approval, replay, cross-Tenant, and atomic
activation Checkpoint remains owned by `W80-CA00S.4` as frozen in the parent
amendment.

## Decision

W80-CA00S.3 is CLOSED. W80-CA00S.4 may bind a submitted immutable revision to
WC `BUSINESS_FORMAL`, fresh OA authority, and atomic approved Budget activation
without changing this request or revision ownership boundary.
