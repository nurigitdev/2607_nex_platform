# W80-CA00X.3: Installed Process Instrumentation And Coverage Closure

## Status

- Status: `COMPLETE`
- Date: `2026-12-17`
- Parent: `W80-CA00X`
- Remote provider: not required
- New process, worker, queue, database, or deployment image: none

## Decision

Service logging is a common owner-service capability, like the shared JobQueue
and worker primitives, with an important ownership distinction:

- `nex_runtime` owns the common instrumentation, envelope fields, safe HTTP
  metadata policy, process lifecycle emitter, redaction, and projection
  contract;
- each owner service instantiates the common primitive against its own
  PostgreSQL store and remains the log system of record;
- NeX-AG does not receive write credentials and does not become a ninth shared
  log database; and
- no collector process, shared queue, or new service was introduced.

The common library therefore removes implementation drift without coupling
owner availability, retention, or migrations.

## Implementation

### Shared API instrumentation

`build_service_app` now installs `ServiceLogHttpMiddleware` for all eight
owner APIs. One completed request emits only:

- process and deployment profile;
- method and resolved route template, never raw path or query values;
- status, outcome, retryability, and latency;
- route operation name;
- request and trace identity; and
- Tenant identity only when the route explicitly binds authoritative Tenant
  context through `bind_authoritative_log_tenant`.

The middleware does not inspect or persist request body, response body,
authorization value, raw prompt, source text, Agent plan, executable plan, or
private document content. Full DEBUG exchange capture remains in the separate
restricted diagnostic-evidence store.

### Shared installed-process emitter

`InstalledProcessLogEmitter` adds scenario-neutral first-class attributes for
process, profile, event code, operation, outcome, Tenant reference, latency,
retryability, and bounded error code. It rejects forbidden diagnostic payload
keys recursively before calling the existing fail-open `ServiceLogEmitter`.

The two instrumentation gaps in the installed 13-process baseline were
closed:

- AE Agent Runtime worker: start, cycle success/idle/partial failure, bounded
  failure, and stop;
- EOS outbox publisher: start, publication cycle, retry scheduling, bounded
  failure, and stop.

Existing WC event delivery, WC assignment dispatch, WA evidence consumer, and
common JobQueue worker emitters remain in place and were not duplicated.

### Machine-readable coverage gate

The installation coverage inventory is frozen at:

`deployment/audits/mybee-w80-ca00x3-installed-process-instrumentation.v1.json`

The audit runner verifies all 8 APIs and 5 installed workers, source markers,
owner-store isolation, forbidden payload guards, authoritative Tenant binding,
and absence of scenario-specific demo or fixture residue:

```text
mybee_w80_ca00x3_instrumentation_audit=pass processes=13 apis=8 workers=5 owners=8 issues=0
```

### Readiness baseline reconciliation

WA consumer readiness already requires the service-log retention history table
introduced in `.2`. Its older test fixture omitted that table. The required
table list is now the owner-source `WA_CONSUMER_REQUIRED_TABLES` inventory and
the readiness implementation and test consume the same source.

## Verification

### Focused unit and regression

- instrumentation and audit contract tests: `21 passed`;
- initial API, AE Runtime, and EOS outbox focused regression: `79 passed`;
- WA readiness reconciliation and focused regression: `45 passed`;
- lint for newly owned modules and edited focused tests: `PASS`;
- `git diff --check`: `PASS`.

### Coverage

- `service_log_instrumentation.py`: statement `100%`, branch `100%`;
- instrumentation plus audit runner: statement/branch rounded total `99%`;
- no global threshold or existing Full Gate policy was changed.

### Actual PostgreSQL

The common installed-process emitter appended, read back, and removed one
Tenant-attributed safe record in every owner test database:

```text
nex-oa      PASS
nex-ag      PASS
nex-ae-api  PASS
nex-cx      PASS
nex-mo      PASS
nex-wc      PASS
nex-eos     PASS
nex-wa      PASS
```

All temporary smoke records were deleted. No provider was contacted.

### Expanded regression

The complete common-runtime plus installed AE/EOS/WC/WA process regression
passed: `2284 passed, 2 skipped`. The skips are the explicitly environment-
gated PostgreSQL pool and WC protected smokes; they remain separately gated and
were not converted to mock success.

## Exit

`W80-CA00X.3` is complete. `W80-CA00X.4` may build the signed AG API-mode
aggregator and deterministic correlated timeline on top of the owner read
contracts and complete installed-process coverage, without adding a collector
or central write path.
