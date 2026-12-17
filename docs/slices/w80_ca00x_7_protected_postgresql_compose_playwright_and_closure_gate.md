# W80-CA00X.7: Protected PostgreSQL, Compose, Playwright, And Closure Gate

## Status

- Status: `COMPLETE`
- Closure date: `2026-12-18`
- Parent: `W80-CA00X`
- Branch: `codex/mybee-w80-diagnostic-logging`
- Remote provider: not required and not contacted
- New process, worker, queue, database, migration, or image: none

## Shared Service-Logging Decision

Service logging is a shared platform capability in the same sense as the
JobQueue and worker foundations, but it is not one global service or one
global database.

`services/_shared/nex_runtime` owns reusable mechanics:

- the canonical structured-log envelope and schema;
- severity and event-code vocabulary;
- `trace_id`, `request_id`, `interaction_id`, `execution_id`, and `job_id`
  correlation;
- nested secret and private-data redaction;
- instrumentation, middleware, and emit helpers; and
- common query, pagination, and retention contracts.

Each owner service continues to own:

- its structured-log source of truth and storage lifecycle;
- service-specific event semantics;
- retention execution, readiness, and failure posture; and
- authorization of its protected projection API.

NeX-AG is the signed, bounded aggregation and correlation plane. It does not
receive owner database credentials, accept owner log writes, or become a
second retention source of truth. AE remains the same-origin Web facade. This
division provides code reuse while preserving service isolation, independent
failure boundaries, and owner accountability.

## Installed Protected Acceptance

The canonical installed profile passed against actual infrastructure:

- actual PostgreSQL for OA, AG, AE, CX, MO, WC, EOS, and WA;
- all `249` expected owner migrations admitted across eight databases;
- canonical Docker Compose and signed service-principal trust;
- actual OpenBao, RustFS, and authenticated Playwright;
- trace search across all eight owners and log detail/timeline navigation;
- source degradation and partial-completeness projection;
- SLO, alert, and incident navigation;
- Tenant-safe projection and direct Platform-route denial;
- cross-Tenant denial and diagnostic payload exclusion;
- restart restoration, deterministic replay, and zero residue.

Installed receipt:

```text
reports/deployment/mybee-w80-ca00x7-protected-closure.json
```

The receipt status is `PASS`; post-restart Platform and Tenant checks are all
true, and cleanup reports `residue_count=0`.

Playwright evidence is retained under:

```text
reports/mybee/w80-ca00x7-protected-closure/
```

The eight numbered screenshots cover Platform trace search, log detail and
timeline, SLO/alert/incident navigation, partial-source posture, Tenant-safe
operations, forbidden Platform access, and both post-restart projections.

## Full Web Acceptance Correction

The first exact-head closure run exposed two acceptance gaps rather than a
product-contract regression:

1. the operations smoke did not provide the fresh administration-capability
   response now required by the fail-closed route; and
2. the Platform log filter tabs could expand the mobile page horizontally.

The smoke now exercises the admitted capability, log search/detail,
observability, retention, and diagnostic-session contracts. The tabs boundary
has stable width and isolated overflow. Focused operations acceptance passed
with `20` requests, `14` checks, and desktop/mobile screenshots.

Full Web acceptance then passed:

- journeys: `6`;
- checks: `73`;
- screenshots: `16`;
- operations-isolation checks: `14`;
- desktop viewport: `1440x900`;
- mobile viewport: `390x844`.

Receipt and operations screenshots:

```text
reports/uiux/full-web-acceptance-v2/receipt.json
reports/uiux/operations-isolation/01-operations-desktop.png
reports/uiux/operations-isolation/02-operations-mobile.png
```

## Exact-Head Repository Full Gate

Command profile:

```text
NEX_QUALITY_GATE_EXECUTION=parallel
NEX_QUALITY_GATE_MAX_PARALLEL=2
NEX_QUALITY_GATE_RUN_ID=w80-ca00x7-full-exact-head-v7-20261217
scripts/quality/run_quality_gate.sh
```

Result:

- status: `PASS`;
- duration: `3184.315s`;
- tests: `2033`;
- statement coverage: `96.01%` against `96.00%`;
- branch coverage: `94.42%` against `94.00%`;
- product statement/branch coverage: `97.96%` / `96.15%`;
- harness statement/branch coverage: `93.53%` / `91.04%`;
- contracts: `300` schemas, `325` examples, `262` negative examples, and
  `10` OpenAPI contracts;
- all nine owner/shared lanes, serial integration, repository-concurrent, and
  repository-protected lanes: `PASS`.

Evidence directory:

```text
reports/quality/parallel/w80-ca00x7-full-exact-head-v7-20261217/
```

The existing Starlette/httpx deprecation notices and Vite module-directive and
bundle-size warnings remain non-blocking compatibility/performance backlog
items. They do not weaken this closure.

## Exit Decision

`W80-CA00X.7` and parent `W80-CA00X` are closed. The installed platform now
has one shared structured-logging contract, owner-scoped persistence and
retention, signed AG aggregation, Platform Operations UI, and a separate
Tenant-safe projection without introducing a central raw-log store.
