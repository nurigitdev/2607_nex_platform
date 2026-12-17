# W80-CA00X.4: AG API-Mode Aggregator And Correlated Timeline

## Status

- Status: `COMPLETE`
- Date: `2026-12-17`
- Parent: `W80-CA00X`
- Remote provider: not required
- New process, worker, queue, database, migration, or image: none

## Decision

Service logging remains a shared `nex_runtime` library capability with an
owner-service system of record. NeX-AG adds only a read-side API-mode
aggregator:

- each of the eight owner services persists and projects its own logs;
- AG calls the signed owner projection and never receives another owner's
  database credentials;
- no collector, central log queue, ninth log store, or deployment process is
  introduced; and
- existing memory and direct-PostgreSQL projection modes remain compatibility
  and test paths. Canonical installed operation uses `api` mode.

## Query Planning

The public `GET /admin/v1/operations/logs` route now applies the frozen query
planning rule:

1. A trace, request, or job correlation query searches all eight admitted
   owners with bounded parallel fan-out.
2. An ordinary time-range query requires `service_id` or a comma-separated
   `service_ids` set.
3. Correlation identity takes precedence over an attempted narrowed service
   set, so a caller cannot accidentally hide a related owner stage.
4. API-mode ordering is deterministic descending
   `(observed_at, service_id, log_id)`.
5. The aggregate cursor is opaque, hash-bound to the complete query, and
   rejected after filter or service-set drift.

Each source is reported independently as `AVAILABLE`, `EMPTY`, `DEGRADED`,
`UNAVAILABLE`, or `NOT_CONFIGURED`. One failed owner therefore produces a
partial `DEGRADED` projection rather than silent omission. If every selected
owner is unavailable, the aggregate projection is `UNAVAILABLE`.

## Implementation

### Signed owner clients

`nex_ag.service_log_aggregation.HttpAgOwnerServiceLogClient` calls:

- `GET /internal/v1/operations/logs`; and
- `GET /internal/v1/operations/logs/{log_id}`.

It propagates request and trace identity, uses an audience-specific AG service
token with `service:call operations:read`, validates owner identity and source
schema, and maps timeout, transport, denial, malformed response, and not-found
outcomes without returning remote private details.

### Bounded aggregation

`AgServiceLogApiAggregator` uses a bounded thread pool, while paging each owner
sequentially with the owner's opaque cursor. It scans at most 500 entries per
owner and at most 4,000 across the current eight-owner inventory. The global
cursor is query-bound and exposes no source cursor or database identity.

The public list/detail routes preserve their paths and existing response
fields. Additive fields include query plan, all-owner source statuses, and the
multi-owner cursor. The OpenAPI contract admits all eight owner service IDs and
the explicit `service_ids` selector.

### Installed trust

Canonical startup trust now issues AG tokens for OA, AG, AE, CX, MO, WC, EOS,
and WA. Every grant has exactly:

```text
service:call operations:read
```

The canonical Compose AG environment resolves the four newly required token
references for AG-self, WC, EOS, and WA. Existing OA, AE, CX, and MO grants were
scope-aligned. No long-lived token or browser-visible service credential was
introduced.

## Verification

### Focused and coverage

- query planner, cursor, HTTP client, partial-source, detail, route, and signed
  eight-owner API integration: `22 passed`;
- `service_log_aggregation.py`: statement/branch rounded coverage `99%`;
- newly owned module and tests Ruff check: `PASS`;
- `git diff --check`: `PASS`.

### Regression

- owner projection, canonical trust/profile, AG aggregation, and OpenAPI
  focused regression: `128 passed` before the final eight-owner addition;
- complete AG operations plus canonical trust regression: `253 passed`;
- AG token adoption, trace, and retention regression: `22 passed`;
- final NeX-AG Slice Gate: `2641 passed`;
- aggregate statement coverage: `99.07%` against `95.00%`;
- aggregate branch coverage: `97.13%` against `94.00%`;
- contract validation: `PASS` (`300` schemas, `325` examples, `262`
  negative examples, `10` OpenAPI contracts);
- Golden Journey transition audit: `PASS`;
- demo/product dependency audit: `PASS`.

The existing Starlette/httpx deprecation warning remains the previously
recorded non-blocking backlog item. No provider or external network endpoint
was used.

## Exit

`W80-CA00X.4` is complete. `W80-CA00X.5` may add the same-origin AE facade,
Platform Operations UI, retention integration, and incident navigation on top
of the now complete installed AG `api` mode. PostgreSQL/Compose/Playwright
protected acceptance remains intentionally assigned to `W80-CA00X.7`.
