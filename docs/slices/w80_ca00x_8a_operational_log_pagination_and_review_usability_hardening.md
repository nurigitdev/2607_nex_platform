# W80-CA00X.8A: Operational Log Pagination And Review Usability Hardening

## Status

- Status: `COMPLETE`
- Closure date: `2026-12-18`
- Parent: `W80-CA00X`
- Branch: `codex/mybee-w80-diagnostic-logging`
- Remote provider: not required and not contacted
- New process, worker, queue, database, migration, or image type: none

## Scope

This corrective slice completes the installed Platform operational-log review
surface with bounded, operator-visible cursor pagination. It preserves the AG
opaque cursor contract and does not introduce a browser offset, total-count
database query, or a second log store.

The Web surface now provides:

- a default page size of `50` rows;
- an explicit `25 / 50 / 100` page-size selector;
- a stable `N페이지 · M건 표시` position summary;
- a dedicated previous/next navigation bar;
- first-page reset when a filter or page size changes; and
- automatic refresh only on the first page.

Selecting the next page disables automatic refresh. A new search, filter
change, page-size change, or first-page refresh creates a new bounded time
window. Next and previous navigation reuse the exact `since` and `until`
values from the first request so the AG query-bound cursor remains valid.

## Corrective Finding

The first installed pagination run exposed an image-provenance mismatch: the
source runner used the new contract while canonical Compose still referenced
the previous AE Web image. Exact-head nine-image release-set rebuild and AE
product-runtime reconciliation closed that deployment drift.

The next protected run found a product defect rather than a test-only issue.
The Web recomputed `since` and `until` on every page request. Because the AG
cursor digest is bound to the complete query, page two was no longer the same
query and failed cursor admission. The Web now freezes the search window for
the whole forward/backward traversal. Unit regression explicitly proves that
page-two and previous-page requests preserve the first request's time window.

## Acceptance

The installed runner generates `120` low-risk natural HTTP calls across OA,
AG, AE, CX, MO, WC, EOS, and WA under one trace. It does not insert log rows.
The Playwright acceptance then:

1. requires at least `100` actual filtered log rows;
2. reads AG `total_after_filters` as the authoritative query result count;
3. traverses every opaque-cursor page in the forward direction;
4. proves page identities are disjoint and their union equals the aggregate
   total;
5. traverses back to page one and proves each restored page has the same
   ordered identities;
6. proves `limit=50`, Trace ID, and event-code filters remain unchanged;
7. proves correlation mode continues to search all owners without a narrowed
   `service_ids` parameter; and
8. proves automatic refresh is unavailable beyond page one.

The final installed execution passed with:

- actual isolated PostgreSQL schemas for all eight owner services;
- canonical Compose and exact-head immutable images;
- `120` natural HTTP calls, all returning `200`;
- dynamic `>=100` log pagination with no duplicate, omission, filter drift,
  or previous-page drift;
- source degradation/recovery, Tenant-safe denial, and restart restoration;
- `16` numbered Playwright screenshots;
- `provider_contacted=false`; and
- `zero_residue=true`.

Focused verification also passed:

- AE Web operations tests: `5 passed`;
- CA00X.8 runner contract tests: `8 passed`;
- CA00X repository regression: `81 passed, 1 skipped` (protected `.7`
  environment gate disabled in the focused run);
- TypeScript typecheck: `PASS`;
- AE Web production build: `PASS`;
- canonical OCI release set: `9/9` images, `12` background checks, `PASS`; and
- canonical AE product runtime packaging: `PASS`.

The Starlette/httpx deprecation and frontend bundle-size/module-directive
messages remain known non-blocking warnings. This corrective slice did not
rerun the complete Repository Full Gate; it preserves the `.7` Full Gate
baseline and adds exact installed pagination acceptance plus the focused CA00X
regression above.

## Evidence

Installed receipt:

```text
reports/deployment/mybee-w80-ca00x8-operational-log-review.json
```

Playwright evidence:

```text
reports/mybee/w80-ca00x8-operational-log-review/
```

The pagination-specific screen is:

```text
reports/mybee/w80-ca00x8-operational-log-review/010_trace_pagination_second_page.png
```

The full sequence is `001_all_owner_period_search.png` through
`016_post_restart_trace.png`.

## Exit Decision

`W80-CA00X.8A` is complete. Platform operators can review large correlated log
sets through a bounded cursor contract without query drift, duplicate or
missing rows, background refresh of historical pages, or a scenario-specific
fixture path.
