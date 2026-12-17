# W80-CA00X.5: Platform Operations UI, Retention, And Incident Integration

## Status

- Status: `COMPLETE`
- Date: `2026-12-17`
- Parent: `W80-CA00X`
- Remote provider: not required
- New process, worker, queue, database, migration, or image: none

## Shared Logging Decision

Service logging is a shared platform capability in the same sense as the
JobQueue and worker foundations, but the shared boundary is deliberately
limited to library and contract concerns:

- `nex_runtime` owns the event envelope, severity and event-code vocabulary,
  trace/request/job correlation, redaction, and instrumentation helpers;
- every owner service remains the system of record for its own log rows,
  retention execution, access policy, and readiness;
- NeX-AG aggregates signed read projections and does not receive owner database
  credentials or become a central write target; and
- AE provides the same-origin browser facade. No browser receives an AG service
  token or calls an owner service directly.

This avoids eight incompatible logging implementations without creating a
shared operational database, global queue, or new collector process.

## Implementation

### Same-origin AE facade

AE now exposes platform-observe routes for log search/detail, source policy,
retention dry-run/history, observability dashboard, SLOs, alerts, and diagnostic
session metadata. Alert acknowledgement/suppression and retention purge require
the separate `platform:operations:control` authority.

The facade:

- revalidates the browser session and scopes through OA;
- forwards an audience-bound signed AE-to-AG service context;
- admits only the eight canonical owner service IDs;
- preserves exact `event_code` filters instead of converting them to free-text
  search; and
- exposes diagnostic manifests as metadata only, never private paths or raw
  prompt/plan content.

### AG retention and incident integration

AG retention policy, dry-run, purge, and history now cover all eight owner
services. API-mode history remains an owner-projected read model with explicit
source availability. Log query identity and opaque cursors include the exact
event-code selector so filter drift fails closed.

The signed-token adoption smoke recognizes the operations authority module as
an installed authority boundary. Existing dashboard, SLO, alert, and incident
contracts are reused; no parallel incident store was introduced.

### Platform Operations workspace

The authenticated Platform Operations screen provides:

- time-range, explicit service-set, severity, event-code, and correlation
  filters;
- all-owner bounded search for trace/request/job correlation;
- per-source `AVAILABLE`, `DEGRADED`, and `UNAVAILABLE` status;
- ordered log results, detail, cross-service timeline navigation, and opaque
  pagination;
- SLO, alert, and incident navigation;
- retention and diagnostic-evidence metadata; and
- auto-refresh that pauses when the browser document is hidden.

Observe and control capabilities are rendered separately. Unknown response
fields are discarded by the browser client allowlists, and the Tenant Admin
projection is not widened by this Slice.

## Verification

### Focused and web

- AE/AG platform operations focused regression: `30 passed`;
- complete AE Web regression: `256 passed` across `51` files;
- TypeScript typecheck: `PASS`;
- production Vite build: `PASS`;
- contract validation: `PASS` (`300` schemas, `325` examples, `262` negative
  examples, `10` OpenAPI contracts).

### Service gates

- NeX-AG Slice Gate: `2643 passed`;
- AG statement coverage: `99.01%`;
- AG branch coverage: `96.99%`;
- NeX-AE Slice Gate: `8025 passed`, `58 skipped`;
- AE statement coverage: `96.24%` against `95.00%`;
- AE branch coverage: `94.02%` against `94.00%`;
- Golden Journey transition audit: `PASS`;
- demo/product dependency audit: `PASS`;
- AE coverage ownership audit: `PASS` with no ownership conflicts.

The existing Starlette/httpx deprecation and frontend bundle-size warnings
remain the recorded non-blocking compatibility/performance backlog. No remote
model provider or external notification endpoint was used.

## Exit

`W80-CA00X.5` is complete. `W80-CA00X.6` may now add the Tenant-safe aggregate
health and audit projection without exposing raw logs, infrastructure identity,
diagnostic evidence, or platform control actions. PostgreSQL, Compose,
Playwright, restart, and cross-tenant protected acceptance remains assigned to
`W80-CA00X.7`.
