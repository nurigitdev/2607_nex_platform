# NeX MyBee W80-CA00X AG Unified Operational Log Aggregation, Tenant-Safe Projection, and Diagnostic Evidence Boundary v1.0

## 1. Status And Authority

- Decision date: `2026-12-17`
- Status: `DESIGN_CLOSED_IMPLEMENTATION_REQUIRED`
- Repository: `nurigitdev/2607_nex_platform`
- Reviewed branch: `codex/mybee-w80-diagnostic-logging`
- Entry baseline: `W80-CA00`, `W80-CA00M`, and `W80-CA00W-B` are the
  governing diagnostic, administrative, and current product baselines
- New product process, worker, queue, daemon, or OCI image: prohibited by
  default
- Database migration: not expected for the first implementation; stop for a
  separate decision if an owner service lacks the admitted service-log store
- Remote model provider: not required
- External log product: not required for this amendment

This controlled amendment productizes the existing structured service-log
contract and NeX-AG operations surfaces. It does not make AG the source of
truth for owner-service logs, authentication audit, business evidence, or
restricted Agent diagnostic payloads.

The following authorities remain in force:

- `W80-CA00` owns restricted `LIVE_JOURNEY` evidence, raw prompt and plan
  admission, secret redaction, private filesystem retention, and evidence
  manifests.
- `W80-CA00M` owns Platform/Tenant administrator scopes, AG observation and
  control separation, Tenant-safe observability, and the same-origin AE Web
  administration facade.
- OA remains the source of truth for identity, session, and authorization
  audit.
- Every owner service remains the source of truth for its structured
  operational logs and domain evidence.
- AG owns cross-service operations projections, SLO evaluation, alerts,
  incidents, operator actions, and references to source-owned evidence.

## 2. Product Goal

Platform operators need one protected NeX-AG surface from which they can:

- search structured operational logs across OA, AG, AE, CX, MO, WC, EOS, WA,
  and installed workers;
- correlate a user request, Agent execution, queue job, approval, and owner
  operation through stable trace identities;
- move from service health or an alert to the exact bounded failure timeline;
- distinguish missing telemetry from a healthy service;
- apply retention, export, and incident actions through audited control
  boundaries; and
- diagnose restart, replay, ACK-loss, dead-letter, and authorization failures
  without reading every container manually.

Tenant administrators need a narrower view. They may see Tenant-attributed
availability, bounded error events, affected product capabilities, safe reason
codes, and correlation references for their own Tenant. They must not receive
raw logs or infrastructure and private-content details.

The result is an integrated operations view, not a centralized business-data
store and not a general SIEM.

## 3. Source-Backed Entry Inventory

| Boundary | Current state | CA00X decision |
| --- | --- | --- |
| Docker logs | canonical Compose uses the `local` driver, bounded size/count, and compression | retain as process stdout/stderr safety net; do not treat it as the structured operational SoR |
| Structured log contract | `service_log_entry.v1` supports eight service IDs, severity, logger, message, trace/request/job, subject, attributes, timestamps, redaction, and retention | retain and version additively; require explicit tenant/process/operation attribution where applicable |
| Structured log persistence | service-owned `SqlAlchemyServiceLogStore` exists; emission is active in selected AE, WC, and WA paths | expand scenario-neutral instrumentation across admitted owner APIs and installed processes |
| Owner log API | owner services expose retention purge/history; no common protected paginated log-query endpoint exists | add one shared protected read-only projection route per owner service |
| AG unified API | `/admin/v1/operations/logs` already supports service, severity, logger, trace, request, job, subject, text, time, sort, cursor, and detail queries | preserve route compatibility and replace incomplete source resolution behind it |
| AG source mode | `postgres` directly reads owner databases; installed canonical profile selects `api`, but `api` currently creates no cross-service registry | make `api` the canonical installed source and implement signed owner-service clients and bounded fan-out |
| AG retention | AG can plan/query retention and dispatch owner retention controls for part of the service inventory | reconcile all eight owners and separate observe from purge/export control |
| Cross-service trace | AG can correlate jobs, events, logs, workers, and selected domain records | add source status, partial-result semantics, and tenant attribution without fabricating completeness |
| Platform observability | AG has SLO, alert, notification, and dashboard projections | connect admitted log signals to alert/incident timelines without making logs alert authority |
| Tenant observability | current projection is primarily CX usage and coarse MO capability state | add safe per-Tenant operational summaries, never raw log projection |
| Diagnostic evidence | `OFF`, `METADATA`, and restricted `LIVE_JOURNEY` modes exist with private files and manifests | keep separate; AG exposes metadata/reference only unless a separately audited evidence-access action is admitted |

The implementation must inventory every service and installed process before
changing code. Absence of an emitter, store, route, tenant reference, trace
propagation, or retention endpoint is recorded as an explicit coverage gap.
It must not be hidden by Docker output or a test-only direct database query.

## 4. Normative Architecture

### 4.1 Owner-service log ownership

Each owner service writes its structured operational log to its own admitted
service-log store in the same service persistence boundary. AG does not append,
update, or delete another service's log rows directly.

Owner services expose a common signed internal projection:

```text
GET /internal/v1/operations/logs
GET /internal/v1/operations/logs/{log_id}
```

The list operation supports bounded filters and opaque cursor pagination. The
detail operation returns one already-redacted structured entry. Both require a
signed AG service principal whose audience is the target owner and whose
scopes include `service:call` and `operations:read`. Retention mutation remains
a separate control route and requires a narrower control scope.

### 4.2 AG query aggregation

The canonical installed mode is `api`. AG resolves the admitted owner
inventory and issues bounded parallel reads with propagated request and trace
identities. It then performs deterministic merge ordering and pagination over
the returned safe projections.

AG records source status for every selected owner:

```text
AVAILABLE | EMPTY | DEGRADED | UNAVAILABLE | NOT_CONFIGURED | DENIED
```

A partial response is explicit. An unavailable service cannot be represented
as an empty successful source. AG may return logs from healthy sources with a
`PARTIAL` completeness status, but an exact trace/evidence export that requires
all selected sources fails closed until completeness is restored.

The AG cursor carries one bounded continuation position per selected source
plus the deterministic global merge boundary. It is integrity-bound to the
caller scope and query digest. AG does not implement global offset pagination
by repeatedly rescanning every owner.

### 4.3 Direct PostgreSQL compatibility

The existing `postgres` source mode remains a development/test compatibility
profile only. It may prove migration and source-store behavior against isolated
test databases. It is not the canonical installed production topology and
must not require AG database credentials for OA, AE, CX, MO, WC, EOS, or WA.

### 4.4 No new collector in the first closure

CA00X does not require Loki, OpenSearch, Elasticsearch, or a new log collector.
The existing structured stores are sufficient to close the first product
boundary without adding a process or image.

High-volume container stdout indexing may be proposed later only after measured
volume, search latency, retention cost, and incident requirements demonstrate
that the owner API boundary is insufficient. Such a backend remains behind an
AG adapter and does not change the authority model defined here.

## 5. Canonical Operational Log Envelope

The existing `service_log_entry.v1` is preserved. A versioned additive contract
must make the following meanings explicit:

```text
log_id
service_id
process_id
deployment_profile
severity
event_code
logger_name
message
observed_at
trace_id
request_id
interaction_id
execution_id
runtime_job_id or job_id
operation_id
tenant_ref                # authoritative or absent
subject_ref               # safe typed reference
outcome
latency_ms
retryable
error_code
attributes                # redacted bounded metadata
schema_version
```

Not every field is required for every event. The following rules are required:

- `tenant_ref` comes from authenticated context or owner persistence, never a
  free-form label, prompt, hostname, Project name, or browser parameter.
- a log with no authoritative Tenant binding is `PLATFORM_SHARED`;
- service and process identities come from installed configuration, not user
  input;
- operation identity uses the canonical owner-service operation ID where one
  exists;
- `event_code` is stable and machine-readable; the message is presentation
  text and does not define semantics;
- trace, request, interaction, execution, and job identities retain their
  distinct meanings and are not substituted for one another;
- latency is an observed duration and cannot be fabricated as zero when the
  boundary did not measure it; and
- replay emits either the same deterministic event identity or an explicit
  replay event according to the event taxonomy, never silent duplicates.

Structured operational logging is non-authoritative diagnosis. Failure to
append an ordinary log does not roll back a successful business transaction,
but it increments an observable emission-failure signal and degrades the
service's logging readiness. Security audit, business evidence, idempotency,
outbox, and state-transition facts retain their existing authoritative and
fail-closed rules; they cannot rely on best-effort logging for correctness.

## 6. Log, Event, Audit, Evidence, And Metric Separation

| Record class | Owner | Purpose | AG treatment |
| --- | --- | --- | --- |
| structured operational log | emitting owner service | bounded diagnosis of runtime behavior | read-only aggregation and correlation |
| operational event | emitting owner or AG | durable typed lifecycle/control fact | read-only aggregation; AG owns its own operator events |
| security/auth audit | OA | login, session, credential, grant, and authorization history | bounded projection/reference only |
| business evidence | EOS, WC, WA, AE, CX, or another domain owner | approval, Journal, artifact, result, content, and lineage facts | identifier/digest/reference only unless a separate protected projection exists |
| metric/SLI | source service or admitted telemetry component | aggregate rate, latency, capacity, and error posture | AG SLO evaluation and dashboard |
| restricted diagnostic evidence | process-scoped CA00 private store | raw prompt, provider exchange, plan, executable input/output, and HTTP payload diagnosis | metadata, manifest, digest, retention status, and audited access reference only |
| Docker stdout/stderr | container runtime | startup and last-resort process diagnosis | Platform-only bounded collection; not Tenant projection |

An implementation must not relabel one class to bypass its authority or
privacy rules. In particular, raw prompt or plan data cannot enter a normal
structured log attribute, and an operational log cannot replace OA audit or
EOS/WA business evidence.

## 7. Platform Administrator Contract

`platform:operations:observe` permits a Platform administrator to:

- search admitted structured logs across selected services and processes;
- filter by time, severity, service, process, event code, operation, trace,
  request, interaction, execution, job, safe subject reference, and explicitly
  selected Tenant;
- inspect cross-service timelines and source completeness;
- navigate from SLO/alert/incident to correlated safe logs;
- view emitter coverage, last-ingested/last-observed posture, retention posture,
  and version drift; and
- inspect diagnostic evidence metadata and manifests without automatically
  receiving raw content.

The observation scope does not permit retention purge, evidence export,
incident mutation, replay, retry, process control, or provider rollout.

`platform:operations:control` plus an operation-specific scope is required for:

- retention execution;
- protected export or legal-hold dispatch;
- alert acknowledgement or suppression;
- incident state mutation;
- retry, replay, recovery, or process control; and
- restricted diagnostic-evidence access where a later policy admits it.

Every control action is independently audited with actor, purpose/reason,
selected source set, query/evidence digest, trace, outcome, and timestamp.

Platform administrator status does not grant unrestricted Tenant business
content access. Redaction applies before AG receives a structured log.

## 8. Tenant Administrator Contract

`tenant:operations:observe` permits only a Tenant-bound safe projection. It may
contain:

- availability and bounded health state by product capability or service;
- counts of the Tenant's safe INFO/WARNING/ERROR/CRITICAL categories over a
  bounded time range;
- safe event code, user-facing reason, first/last observed time, and resolved
  or active status;
- affected interaction/request reference when it belongs to the Tenant;
- incident reference and operator-visible public update when explicitly
  published for that Tenant; and
- support correlation reference suitable for escalation to a Platform
  operator.

It must not contain:

- raw structured log rows or arbitrary free-text search;
- stack traces, source paths, SQL, database/object keys, hostnames, IPs, ports,
  provider endpoints, model/GPU internals, or container identities;
- prompts, plans, provider input/output, documents, attachments, embeddings,
  private evidence, or business payloads;
- another Tenant's identity, counts, timing, incidents, or usage;
- PLATFORM_SHARED event detail that could reveal infrastructure or another
  Tenant through subtraction; or
- retention, export, replay, retry, and control commands.

Tenant-safe projection is generated server-side from authoritative
`tenant_ref`. Missing attribution is never repaired with a UI filter. Small
cohorts, login failures, and subject-level error patterns use aggregation and
difference-attack guards.

## 9. Normal User And Support Projection

A normal authenticated user may see only the existing owner-scoped progress,
result, and user-facing error surfaces for the user's own interaction. The
central log UI is not exposed to ordinary users.

A Tenant support/operator role, if admitted, remains read-only and receives no
more data than the Tenant administrator safe projection. Role names alone do
not grant access; the server-issued scope and exact Tenant binding are
required.

## 10. Query, Cursor, And Correlation Contract

### 10.1 Query planning modes

AG classifies each interactive log query before contacting an owner service.
The canonical default is:

```text
trace-based query
  -> search every admitted owner-service through bounded parallel fan-out

ordinary time-range query
  -> search only the explicitly selected owner-service set
```

A trace-based query contains at least one admitted correlation identity:

```text
trace_id | request_id | interaction_id | execution_id | job_id
```

The correlation identity may cross an API, worker, queue, approval, and owner
operation boundary, so AG must not assume that the service in which the ID was
first observed is the only relevant source. AG queries the complete admitted
owner inventory with configurable bounded concurrency, one source deadline,
and one circuit-breaker state per owner. It then reports source completeness
and merges the returned timeline deterministically.

An ordinary time-range query without a correlation identity must include at
least one explicit `service_id`. The UI does not default such a query to “all
services.” A Platform administrator may deliberately select multiple services
or an explicit all-service scope, but the request remains subject to the
interactive time-window, page-size, fan-out, and query-cost policy. An empty
service selection fails validation rather than causing an accidental
platform-wide scan.

Tenant-safe observation does not expose this raw query planner. It evaluates
only the Tenant-attributed safe projection defined in Section 8.

### 10.2 Query identity and cursor

The AG platform query binds:

```text
caller authority and selected administrative scope
selected service/process inventory
normalized time range
severity/event/operation filters
trace/request/interaction/execution/job/subject filters
explicit Tenant filter, if any
text query after policy validation
sort order, page size, and incoming cursor
source contract versions
redaction policy version
```

The query digest is deterministic. The cursor is opaque and bound to the query
digest, source inventory, merge key, and caller scope. It cannot be reused for
another Tenant, filter, administrator, or source generation.

Deterministic merge order is:

```text
observed_at DESC, service_id ASC, process_id ASC, log_id ASC
```

Clock skew beyond the admitted tolerance is visible as source degradation; it
is not silently reordered into a false causal sequence. Cross-service timeline
uses correlation identities and causation links where available, not timestamp
order alone.

Platform query limits remain bounded. Owner APIs must push down filters before
returning data. AG must not retrieve unbounded owner logs and filter them only
in memory. The source contract defines maximum page size, maximum interactive
time range, request deadline, bounded fan-out concurrency, and per-source
circuit-breaker posture. A larger historical export is a separate audited
control operation, not an oversized interactive query.

## 11. Redaction And Diagnostic Evidence Boundary

The existing sensitive-key rules remain mandatory and are expanded by explicit
contract tests for nested objects, lists, aliases, headers, URLs, exception
messages, and free-text accidental-secret patterns.

Normal structured logs never contain:

- passwords, password hashes, tokens, cookies, authorization headers, API keys,
  client secrets, database URLs, private keys, or credential references;
- raw prompts or user messages;
- AgentContext, provider request/response, candidate payload, AgentPlan,
  ExecutablePlan, step input/output, or unrestricted WorkResult;
- document/chunk text, attachment bytes, embeddings, object-storage keys, or
  owner-private storage references; or
- unrestricted personal identifiers or contact data.

When `LIVE_JOURNEY` is enabled, CA00 private evidence may contain admitted raw
Agent/API data after mandatory secret redaction. AG may show:

- session ID and evidence mode;
- service/process coverage;
- start/end and retention expiry;
- manifest and evidence digest;
- integrity status;
- raw-content-present boolean; and
- an audited access/export action reference.

AG does not inline raw evidence in normal log results or Tenant-safe views.
Ordinary startup remains `OFF`.

## 12. Retention, Export, And Failure Semantics

Structured log retention remains owner-executed. AG provides policy projection,
dry-run, dispatch, history, and aggregate posture. The canonical default remains
30 days unless a narrower owner policy is admitted; legal hold and security
audit retention are separate contracts.

Retention execution must be:

- explicit, idempotency-bound, and source-owner executed;
- dry-run by default;
- bounded by maximum delete count and cutoff;
- protected by Platform control authority;
- recorded in AG operator audit and owner retention history; and
- unable to delete business evidence, OA audit, incident records, or CA00
  diagnostic evidence through the service-log route.

Owner API timeout, malformed response, revision mismatch, denied token, and
partial source failure produce typed source states. AG does not retry
unboundedly in an interactive request. A bounded retry policy may be used only
for retryable transport failure.

AG restart loses no owner logs because the owner remains the SoR. Cached query
results, if introduced, are non-authoritative and expire. Replay of the same
query is a read; replay of a control action follows its existing idempotency
contract.

## 13. SLO, Alert, And Incident Integration

Admitted log event codes may contribute signals to existing SLO and alert
policies. A free-text message must never trigger control logic.

The integrated AG flow is:

```text
owner structured log/event/metric
  -> bounded AG observation
  -> SLI/SLO evaluation
  -> alert
  -> incident/operator review
  -> correlated timeline and source evidence references
  -> audited operator action
```

Logs remain evidence for an alert; they are not the alert state machine. Alert
acknowledgement or suppression does not mutate or delete source logs. Incident
closure records the reason, operator, affected source set, timeline digest, and
runbook result without copying private business payloads.

## 14. AE Web Information Architecture

The existing authenticated Administration hierarchy is extended without
creating a second authority surface.

### 14.1 Platform administrator

`Administration > Platform Operations` contains:

- Overview;
- Services and Processes;
- Operational Logs;
- Traces and Timelines;
- SLO, Alerts, and Incidents;
- Diagnostic Evidence Sessions; and
- Retention and Export controls.

The initial log view uses dense table/list presentation with time, severity,
service/process, event code, safe message, Tenant attribution class, and trace
reference. Detail is a side panel or dedicated page with redacted attributes
and correlation navigation. Raw JSON is not the default user presentation.

### 14.2 Tenant administrator

`Administration > Tenant Service Status and Usage` contains:

- service/capability status;
- Tenant-attributed issue summaries;
- affected request/interaction references owned by the Tenant;
- public incident updates; and
- support correlation references.

It does not contain a raw log tab, arbitrary text search, diagnostic evidence,
or control buttons.

All browser calls use AE same-origin facades. Browser code never receives an
AG service token or calls AG/owner internal routes directly. Hidden navigation
does not replace direct-route authorization.

## 15. Compatibility And Rollout

- Existing `service_log_entry.v1` rows remain readable.
- Existing AG `/admin/v1/operations/logs` clients remain compatible.
- `postgres` mode remains test-only compatibility until explicitly retired.
- `api` mode becomes complete before installed startup requires it.
- An owner without a log projection endpoint is reported `NOT_CONFIGURED`; AG
  does not silently fall back to direct database access.
- Existing retention endpoints remain valid and are extended to EOS and WA
  only through the shared contract and signed trust boundary.
- Existing CA00 evidence files and reports are not imported into owner log
  tables.
- Cutover is guarded by an immutable owner inventory and source-contract
  admission record with rollback to the prior AG observation composition.

## 16. Implementation Slices

### W80-CA00X.1: Source Inventory And Unified Log Contract Freeze

- inventory all service/process emitters, stores, routes, tenant attribution,
  retention, trace propagation, and installed configuration;
- freeze the additive structured log envelope and event taxonomy;
- classify Docker logs, structured logs, operational events, audit, metrics,
  business evidence, and diagnostic evidence.

### W80-CA00X.2: Owner-Service Protected Log Projection Foundation

- add the shared signed internal list/detail projection contract;
- implement bounded filters, cursor, redaction, source version, and source
  status;
- activate the contract for all eight owner services without direct AG writes.

### W80-CA00X.3: Installed Process Instrumentation And Coverage Closure

- add scenario-neutral structured emitters to admitted API and worker lifecycle,
  queue, retry, dead-letter, authorization, and owner-operation boundaries;
- bind process, operation, tenant, and correlation identity correctly;
- publish emitter coverage and prohibit raw diagnostic payload leakage.

### W80-CA00X.4: AG API-Mode Aggregator And Correlated Timeline

- implement signed owner clients, bounded parallel fan-out, deterministic merge,
  opaque cursor, partial-source semantics, and detail resolution;
- implement the canonical query planner: correlation searches cover every
  admitted owner through bounded parallel fan-out, while ordinary time-range
  searches require an explicit service set;
- preserve the public AG query route and make installed `api` mode complete;
- keep direct PostgreSQL mode test-only.

### W80-CA00X.5: Platform Operations UI, Retention, And Incident Integration

- add same-origin AE facades and role-aware Platform Operations log/timeline
  views;
- connect safe log signals to SLO, alert, incident, and runbook references;
- reconcile all-owner retention dry-run/dispatch/history and diagnostic session
  metadata.

### W80-CA00X.6: Tenant-Safe Operational Projection

- add authoritative Tenant attribution and safe per-Tenant issue summaries;
- enforce aggregation, privacy, cross-Tenant, infrastructure, and diagnostic
  exclusions;
- expose only the admitted AE Tenant administration view.

### W80-CA00X.7: Protected PostgreSQL, Compose, Playwright, And Closure Gate

- verify actual owner PostgreSQL stores and signed API aggregation;
- verify unavailable/malformed/denied sources, restart, replay, retention,
  cursor binding, clock skew, source version drift, and partial completeness;
- prove Platform/Tenant authority separation, nested redaction, cross-Tenant
  denial, zero diagnostic leakage, and zero residue;
- capture Platform and Tenant administrator Playwright evidence;
- run the admitted two-lane Repository Full Gate and record As-Built closure.

## 17. Acceptance Matrix

| Requirement | Acceptance |
| --- | --- |
| owner ownership | AG cannot append, update, or directly delete another owner's structured logs |
| installed source | canonical `api` mode aggregates all admitted owners without owner DB credentials |
| completeness | unavailable, denied, malformed, empty, and unconfigured sources are distinguishable |
| correlation | trace/request/interaction/execution/job identities produce a deterministic timeline |
| query planning | correlation search covers all admitted owners with bounded parallelism; ordinary time-range search requires an explicit service set |
| query safety | filters are pushed down, pages are bounded, cursors are query/scope-bound |
| log coverage | admitted service and worker lifecycle paths emit scenario-neutral structured events |
| redaction | secrets, prompt/plan data, private content, and infrastructure details never enter normal projections |
| Platform observe/control | read authority cannot purge, export, replay, or mutate incidents |
| Tenant safety | Tenant Admin sees only own attributed safe summaries and no raw log rows |
| diagnostic separation | LIVE_JOURNEY raw evidence remains private and appears only as metadata/reference in AG |
| retention | owner executes idempotent bounded retention and AG records audited dispatch/history |
| incident integration | alerts and incidents link to safe source evidence without mutating source logs |
| restart/replay | AG and owner restart do not duplicate or lose authoritative source records |
| protected closure | actual PostgreSQL, Compose, Playwright, privacy negatives, zero residue, and Full Gate pass |

## 18. Explicit Non-Goals

This amendment does not:

- introduce Kubernetes, a multi-host control plane, or a new deployment image;
- require Loki, OpenSearch, Elasticsearch, or another external log backend;
- copy every Docker stdout/stderr line into AG PostgreSQL;
- give AG direct production credentials to owner-service databases;
- replace OA authentication/session audit or EOS/WC/WA business evidence;
- expose raw logs, prompt/plan data, private documents, provider payloads, or
  infrastructure details to a Tenant administrator;
- make Platform administrator status an unrestricted Tenant-content reader;
- infer Tenant identity from text, Project names, hostnames, or UI filters;
- trigger retries, replay, remediation, or control from free-text log messages;
- create a second alert, incident, retention, audit, or diagnostic evidence
  state machine; or
- claim Repository Full Gate or installed live acceptance completion merely by
  creating this design document.

## 19. Entry And Exit Gates

Implementation may enter `.1` only from a clean source inventory that includes
OA, AG, AE API, AE workers, CX, MO, WC workers, EOS processes, WA consumers,
Traefik, OpenBao, RustFS, and the remote-provider proxy boundary. Infrastructure
components without the common application schema are classified separately;
their container logs do not silently become owner-service structured logs.

CA00X is closed only when:

1. installed `api` mode returns complete or explicitly partial cross-service
   structured-log projections;
2. all eight owner-service boundaries have admitted store/read/retention
   posture or an explicit non-applicable decision;
3. Platform and Tenant administrator views prove their different data and
   command surfaces;
4. raw diagnostic evidence is absent from normal and Tenant-safe logs;
5. restart, replay, cursor, retention, source failure, and cross-Tenant tests
   pass against actual PostgreSQL and canonical Compose;
6. Playwright evidence is captured with semantic assertions; and
7. the exact-head Repository Full Gate passes and As-Built evidence is recorded.

## 20. Final Decision

NeX-AG is the canonical operations management plane for unified observation,
correlation, alert/incident integration, and audited operational control. It is
not the universal raw-log or business-evidence source of truth.

The first implementation extends the existing structured log stores through
signed owner-service projection APIs and completes AG `api` mode. Tenant
administrators receive only an authoritative Tenant-safe issue projection.
Restricted Agent diagnostic evidence remains a separate CA00 private plane.

