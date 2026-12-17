# W80-CA00X.6: Tenant-Safe Operational Projection

## Status

- Status: `COMPLETE`
- Date: `2026-12-17`
- Parent: `W80-CA00X`
- Remote provider: not required
- New process, worker, queue, database, migration, or image: none

## Shared Logging Boundary

Service logging remains a shared platform capability, but the shared boundary
is a reusable library and contract rather than one global log store:

- `nex_runtime` owns the event envelope, severity and event-code vocabulary,
  correlation fields, redaction, and instrumentation helpers;
- each owner service remains the system of record for its log rows, retention,
  access policy, and readiness;
- NeX-AG performs signed, bounded read aggregation and never receives owner
  database credentials or becomes a central write target; and
- AE exposes the admitted same-origin browser facade.

This follows the same reuse principle as JobQueue and worker foundations while
preserving owner-service isolation and failure boundaries.

## Implementation

### Authoritative tenant attribution

AG adds a Tenant-safe issue projector over the existing API-mode service-log
aggregator. A log entry is eligible only when its normalized attributes carry
the exact authoritative tenant reference:

```text
tenant_ref = {"type": "oa.tenant", "id": <session tenant>}
```

Free text, raw messages, trace content, user-provided fields, and browser
filters are never used to infer tenant ownership. The projector queries the
eight canonical owner services with bounded pages and entry counts, then emits
only aggregate service/event summaries.

### Privacy-preserving projection

The projection exposes:

- safe source availability: `AVAILABLE`, `DEGRADED`, or `UNAVAILABLE`;
- service and capability identity;
- normalized severity and event code;
- count bands instead of exact small-cohort counts;
- first/last observed timestamps;
- hashed support and affected-request references; and
- admitted public incident status and message codes.

It excludes raw log messages, logger names, arbitrary attributes, infrastructure
endpoints, service-token state, private diagnostic evidence, stack traces,
platform controls, and retention controls. Opaque pagination cursors are bound
to Tenant, window, end time, offset, and query hash so selector drift fails
closed.

### Existing Tenant observability compatibility

The existing CX storage and MO capability health projection remains intact.
The new `operations` projection is additive and supports only the admitted
`24`, `72`, and `168` hour presets. Existing custom aggregators that do not
provide the issue projector receive an explicit `NOT_CONFIGURED` empty safe
projection rather than an implicit fallback.

AE forwards the authenticated session Tenant and the admitted window/cursor
parameters. The browser cannot supply a different Tenant selector and never
receives an AG service token.

### Tenant Administration UI

The Tenant service-status view now provides:

- fixed 24/72/168-hour window selection;
- owner-source availability and safe capability labels;
- aggregated issue summaries and hashed support references;
- public incident summaries;
- opaque next-page navigation; and
- loading, empty, and source-degradation states.

Raw search, log detail, diagnostic evidence, retention, incident mutation, and
platform control actions remain exclusive to the Platform Operations surface.

## Verification

### Focused, contract, and web

- Tenant-safe AG/AE focused regression: `24 passed`;
- complete AE Web regression: `257 passed` across `51` files;
- focused administration web regression: `11 passed`;
- TypeScript typecheck: `PASS`;
- production Vite build: `PASS`;
- contract validation: `PASS` (`300` schemas, `325` examples, `262` negative
  examples, `10` OpenAPI contracts);
- `git diff --check`: `PASS`.

### Service gates

- NeX-AG Slice Gate: `2645 passed`;
- AG statement coverage: `98.90%`;
- AG branch coverage: `96.56%`;
- NeX-AE Slice Gate: `8027 passed`, `58 skipped`;
- AE statement coverage: `96.24%` against `95.00%`;
- AE branch coverage: `94.02%` against `94.00%`;
- Golden Journey transition audit: `PASS`;
- demo/product dependency audit: `PASS`;
- AE coverage ownership audit: `PASS` with no ownership conflicts.

The existing Starlette/httpx, Python sqlite adapter, Vite module-directive, and
frontend bundle-size warnings remain non-blocking compatibility/performance
backlog items. No remote model provider was used.

## Exit

`W80-CA00X.6` is complete. `W80-CA00X.7` may now execute protected PostgreSQL,
canonical Compose, Playwright, restart/replay, cross-Tenant denial, and final
As-Built closure against the Tenant-safe and Platform Operations surfaces.
