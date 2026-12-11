# W80-CA00S.2 Annual Budget Book and Mother Project

## Status

- State: CLOSED
- Date: 2026-12-11
- EOS migration: `2567_eos_annual_budget_book`
- Remote provider: not required
- Next Slice: `W80-CA00S.3`

## Product Boundary

This Slice adds the annual Company/Fiscal-Year Budget Book authority without
creating another Project or approval system. The existing EOS Project
application and committee-approved Project remain the Mother Project SoR. A
Budget Book may reference only an active, approved root Project with an
effective approved Company binding and a Project Code year matching the fiscal
year.

The persisted Budget Book is immutable and versioned. It fixes:

- one Budget Book identity per Tenant, Company, and fiscal year;
- `CHILD_ONLY` as the standard posting policy;
- approved `MOTHER_AND_CHILD` as the only alternate policy;
- effective-dated policy changes;
- `ACTIVE -> CLOSING -> CLOSED` lifecycle with terminal `CLOSED`;
- exact BUSINESS_FORMAL proof and fresh OA `finance:budget:approve` authority;
- exact semantic-hash replay through the existing EOS business transaction and
  outbox boundary; and
- restart-safe current-policy resolution from PostgreSQL-compatible storage.

The Slice does not introduce a direct Project-create path, a Budget-specific
queue, a second approval store, child fan-out, account amounts, commitments, or
posting authority. Delegated child approval and atomic Budget binding remain in
the approved `.4` finalizer boundary.

## Implementation

- Added `eos_budget_book` through migration
  `2567_eos_annual_budget_book`.
- Added canonical create, revise, and current-policy operations:
  - `FINANCE.BUDGET_BOOK.CREATE`
  - `FINANCE.BUDGET_BOOK.REVISE`
  - `FINANCE.BUDGET_BOOK.GET`
- Added EOS repository, service, API, dependency composition, app registration,
  public exports, and OpenAPI contracts.
- Preserved the historical `2.1.0-p8-s*` OpenAPI version prefix while appending
  the MyBee W80 contract marker.
- Kept all table, constraint, and index identifiers within PostgreSQL's
  63-byte identifier limit.

## Fail-Closed Coverage

Tests cover inactive or missing LegalEntity, missing or non-root Mother,
Project-Code year mismatch, absent Company binding, duplicate annual identity,
non-sequential revision, effective-date rollback, terminal lifecycle, semantic
hash mismatch, missing approval proof, stale or denied OA authority, missing
transaction session, malformed scalar/date fields, service absence, admission
denial, API path mismatch, exact replay, and restart reconstruction.

No Tenant, Company, Project, year, amount, or scenario value is present in
product code. Test identities are isolated fixtures only.

## Verification

- focused Budget Book, historical Budget, migration, OpenAPI, and transaction
  regression: PASS;
- focused post-hardening regression: `81 passed`;
- EOS Slice Gate: `2,961 passed`, `81 skipped`;
- statement coverage: `96.70%`;
- branch coverage: `94.64%`, above the `.1` baseline of `94.59%`;
- `budget_book_api.py` branch coverage: `100.00%`;
- `budget_books.py` branch coverage: `98.65%`;
- contract validation: PASS (`284` schemas, `324` examples, `261` negative
  examples, `10` OpenAPI documents);
- Golden Journey transition audit: PASS;
- product dependency audit: PASS;
- evidence: `reports/quality/w80-ca00s2-eos-slice-gate.json`;
- `ruff` and `git diff --check`: PASS.

The actual EOS/WC/OA PostgreSQL approval and delegated-child checkpoint remains
owned by `W80-CA00S.4`, as frozen in the parent amendment. This Slice performs
no remote-provider or Playwright work.

## Decision

W80-CA00S.2 is CLOSED. W80-CA00S.3 may add Budget request and immutable Account
line revisions against this annual authority, without changing the Project,
approval, business-operation, or outbox ownership boundaries.
