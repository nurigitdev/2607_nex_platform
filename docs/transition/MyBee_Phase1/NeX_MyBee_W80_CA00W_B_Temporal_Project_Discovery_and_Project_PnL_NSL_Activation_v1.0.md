# NeX MyBee W80-CA00W-B Temporal Project Discovery and Project P&L NSL Activation v1.0

## 1. Status And Authority

- Decision date: `2026-12-16`
- Status: `DESIGN_CLOSED_IMPLEMENTATION_REQUIRED`
- Repository: `nurigitdev/2607_nex_platform`
- Reviewed branch: `codex/mybee-w80-diagnostic-logging`
- Entry baseline: `W80-CA00W-A` is `CLOSED_STAGE_B_ENTRY_APPROVED`
- New service, process, worker, queue, daemon, or image: prohibited
- Database migration: not expected; stop for a separate decision if existing
  immutable evidence cannot support a deterministic query
- Remote model provider: required only for IA live acceptance, not for the
  deterministic owner-service, NSL, admission, or PostgreSQL implementation

This controlled amendment activates natural-language Project discovery and
Project P&L reads on top of the Stage A temporal-authority foundation. It does
not create a second Project, membership, accounting-period, or P&L system of
record.

The following authorities remain in force:

- `W80-CA00W-A` owns immutable membership history, OA historical evidence,
  fresh `HISTORICAL_SELF` decisions, and completeness limits.
- `W80-CA00V` owns Canonical Owner-Service Operation convergence and the rule
  that a Product Operation is a contract/handler, not a new process.
- `W60-CA01` owns immutable GL lineage, Project P&L projection, payroll
  suppression, and difference-attack protection.
- `W70-CA01` owns NSL source, Tool contract, signed Skill Pack, Product
  Capability Registry, activation lock, and rollback discipline.

## 2. Product Goal

An authenticated user may ask IA, in natural language:

- which Projects the user currently participates in;
- which Projects the user participated in during a year, month, or date range;
- details of one Project identified by Project Code or an unambiguous name;
- P&L summaries for the user's admitted Projects; or
- P&L for one admitted Project and accounting period/range.

The same capability must remain available through menu/API entry points. Menu
and Agent paths converge on the same EOS owner-service query handlers and the
same OA decisions. NSL does not query a database or implement authorization.

## 3. Source-Backed Entry Inventory

| Boundary | Current state | Stage B decision |
| --- | --- | --- |
| `PROJECT.PROJECT.LIST` | EOS API exists and filters current ACTIVE membership; no temporal selector | extend the owner handler with normalized temporal/status filters |
| `PROJECT.PROJECT.GET` | EOS API exists by internal Project UUID; current authority only | add Project-Code-first resolution and temporal detail while retaining the UUID route as compatibility surface |
| Project READ NSL artifacts | P8 admission evidence records GET/LIST semantic hashes, but the current platform repository does not contain their `.ns` sources and the installed registry does not activate them | recover and verify exact NSL source provenance; never recreate a source from a remembered hash |
| `FINANCE.PROJECT_PNL.GET` | EOS query, D04 `.ns`, adapter, and installed active capability exist for exact Project/period current reads | preserve v1 identity; publish a versioned temporal contract only after compatibility proof |
| `FINANCE.PROJECT_PNL.LIST` | no canonical operation, API, NSL source, adapter, or registry entry | add a bounded set-based owner-service query and NSL READ Skill |
| P&L projection | durable EOS projection by tenant/company/Project/accounting period/version | reuse; no new monetary SoR |
| P&L refresh | `FINANCE.PROJECT_PNL.RECONCILE` exists separately and can mutate durable projection state | never invoke implicitly from LIST/GET; stale reads return typed freshness evidence |
| Historical authority | OA server-only `HISTORICAL_SELF` decision and EOS/OA immutable evidence are active | consume the Stage A receipt; no NSL-local or browser-side authorization |
| IA planning | current profiles recognize selected Project/P&L operations, but do not implement the complete temporal selector grammar | add bounded intent/context contracts and clarification behavior |

The existing active Product Capability Registry and its locks are immutable.
Stage B creates a new signed registry/admission/activation set; it does not
rewrite the current release in place.

The entry inventory is anchored to these repository sources:

- EOS Project operation descriptors:
  `services/nex-eos/nex_eos/project_api.py`
- EOS P&L operation descriptor and query implementation:
  `services/nex-eos/nex_eos/project_pnl_api.py` and
  `services/nex-eos/nex_eos/project_pnl_query.py`
- admitted P&L READ source:
  `domains/mybee/skills/d04_accounting/project_pnl_get.v1.ns`
- installed capability baseline:
  `deployment/environments/ae-product-capability-registry.mybee-m1.v9.json`
- current D12 source inventory:
  `domains/mybee/skills/d12_project/`

These paths establish current behavior only. Immutable hashes, signed bundle
identity, and source provenance must still be independently verified during
`.1` and `.6`; a repository path alone is not admission evidence.

## 4. Canonical Operation Family

| Operation | Semantics | Result |
| --- | --- | --- |
| `PROJECT.PROJECT.LIST` | READ | bounded Projects in which the current subject has proven membership at/within the requested time selector |
| `PROJECT.PROJECT.GET` | READ | one Project detail resolved by Project Code or an unambiguous server-side name resolver |
| `FINANCE.PROJECT_PNL.LIST` | CONFIDENTIAL READ | bounded, privacy-protected P&L summaries for admitted Project-period pairs |
| `FINANCE.PROJECT_PNL.GET` | CONFIDENTIAL READ | one privacy-protected Project P&L result for an admitted accounting period/range |

These operations are side-effect free. They must not:

- refresh or rebuild P&L;
- allocate costs;
- mutate Project state or membership;
- call WC;
- create an approval, Runtime wait, or business job;
- infer a broader subject or Tenant from the prompt; or
- return a candidate count that leaks denied Projects.

`FINANCE.PROJECT_PNL.RECONCILE` remains a separate explicit operation with its
own authority, idempotency, replay, and evidence contract.

## 5. Temporal Selector Contract

### 5.1 Canonical selector

The owner-service request uses a typed selector:

```text
temporal_selector_version = project-temporal-selector.v1
mode = CURRENT | AS_OF | DATE_RANGE | FISCAL_YEAR | FISCAL_MONTH
as_of                    # AS_OF only
range_start/range_end    # DATE_RANGE only, half-open [start, end)
fiscal_year              # FISCAL_YEAR/FISCAL_MONTH
fiscal_month             # FISCAL_MONTH only
business_timezone
status_filter[]
project_code             # GET only
name_query               # server-side resolver candidate only
limit
cursor
```

The browser, model, and NSL may propose business filters. They cannot provide
`tenant_id`, `requester_subject_id`, internal Project UUID, membership evidence,
OA snapshot evidence, Company authority, or an authorization receipt.

### 5.2 Defaults

- Project discovery with no temporal phrase uses `CURRENT` at the server clock
  in the admitted Company timezone.
- P&L with no period phrase uses the current fiscal year containing the server
  date. The response always displays the applied fiscal range.
- `CURRENT` Project discovery includes `ACTIVE`, `INACTIVE`, and `CLOSING` by
  default and excludes `CLOSED`; “진행 중” narrows to `ACTIVE`.
- Historical queries do not default to an unbounded “all time” range.
- Tenant/Company timezone comes from authoritative configuration. The fallback
  remains `Asia/Seoul`, never a model-selected timezone.

### 5.3 Status vocabulary and clarification

| User expression | Canonical state |
| --- | --- |
| 진행 중, active | `ACTIVE` |
| 보류, 중지, hold | `INACTIVE` |
| 종료 중 | `CLOSING` |
| 종료, 완료, closed | `CLOSED` |

An unqualified `close` is ambiguous between `CLOSING` and `CLOSED` and requires
clarification. Invalid dates, inverted ranges, future `as_of`, unknown fiscal
periods, multiple Project-name candidates, and conflicting status/time filters
also stop with a typed clarification or fail-closed result.

## 6. Candidate Discovery And Authorization

### 6.1 Project LIST

The deterministic flow is:

```text
session / AgentContext subject
  -> normalize temporal and status filters
  -> EOS membership-history candidate scan
  -> EOS Project lifecycle evidence resolution
  -> EOS point evidence for one instant inside each requested overlap
  -> OA fresh historical-read decision
  -> authorized Project projection
  -> stable sort, bounded cursor, result hash
```

Candidate discovery never authorizes disclosure. A candidate is returned only
after Stage A evidence and a fresh OA decision agree. Missing, partial,
divergent, or pre-foundation-insufficient evidence omits the candidate and
records a bounded diagnostic reason without revealing its identity.

### 6.2 Project GET

The caller supplies a Project Code or an unambiguous name candidate. EOS
resolves the internal UUID. The response uses Project Code as its public
identity. UUID may remain in internal evidence only and is not emitted to the
IA user projection.

### 6.3 Bounded OA decision batch

LIST operations would otherwise create an N+1 network boundary. Stage B may
add a server-only bounded batch endpoint over the existing Stage A decision:

```text
POST /internal/v1/auth/project-historical-decisions:batch
maximum items = 100
one tenant + one subject + one action + one normalized request
one current-authority resolution
one independent hash-bound receipt per Project evidence item
```

The batch endpoint is an optimization, not a new authority model. One invalid
item cannot turn another denial into an allow. Cross-Tenant or cross-subject
mixing rejects the whole request before evidence resolution.

## 7. Project P&L Privacy And Period Semantics

### 7.1 Period resolution

EOS resolves calendar input to authoritative `eos_accounting_period` rows.
Year/month text never becomes a free-form SQL filter. Project P&L LIST/GET reads
existing immutable projection versions and returns projection watermark and
freshness status.

### 7.2 Membership containment

Project identity discovery may prove any overlap with a membership interval.
P&L amount disclosure is stricter:

```text
[accounting_period_start, accounting_period_end)
must be fully contained in
[membership_valid_from, membership_valid_to)
```

A partial-month membership does not authorize the entire monthly aggregate.
It returns `PNL_PERIOD_NOT_FULLY_AUTHORIZED` unless a separate current
privileged finance policy is explicitly admitted in a future amendment.

### 7.3 Privacy

Every Project-period result passes the existing EOS P&L privacy guard after the
Stage A OA decision. The list projection applies privacy per item and again at
the response level. It preserves:

- payroll detail suppression;
- minimum cohort and difference-attack controls;
- Project/Company/Tenant binding;
- projection version and watermark lineage;
- no denied-candidate count or hidden total; and
- no implicit reconciliation when data is stale.

If a projection is absent or stale, the read returns typed not-found/freshness
metadata. It does not fabricate zero P&L and does not run
`FINANCE.PROJECT_PNL.RECONCILE` automatically.

## 8. Query And Result Identity

Each query hash binds:

```text
operation_id and exact Skill version
tenant/company/requester derived from trusted context
normalized temporal/status/Project filters
accounting-period identities
Stage A decision receipt refs/hashes
privacy policy version
sort order, limit, and incoming cursor hash
```

Each result hash binds only the post-authorization, post-privacy projection,
including applied filters, Project Code, period labels, freshness/watermark,
authorized items, and next opaque cursor.

Pagination rules:

- maximum `100` Project items or Project-period rows per page;
- deterministic order by Project Code, then period start;
- opaque cursor bound to tenant, subject, selector hash, and last authorized
  key;
- no offset pagination over unauthorized candidates; and
- no total count derived from denied rows.

READ replay may recompute against a newer current-authority revision. A changed
authority revision produces a new decision/result hash; an old receipt is not a
bearer credential.

## 9. Owner And Runtime Responsibilities

| Component | Responsibility |
| --- | --- |
| OA | current subject/Tenant/scope decision, EOS/OA historical evidence agreement, bounded receipt/batch receipt |
| EOS | temporal selector normalization, Project Code/period resolution, membership/lifecycle evidence, Project/P&L handlers, privacy, watermark, cursor |
| AE API | strict EOS/OA consumers, NSL adapter registration, trusted AgentContext binding, result publication |
| IA/Product Coordinator | intent selection, ambiguity handling, role-scoped plan, user-facing result summary |
| NSL | deterministic one-operation READ execution over typed inputs; no DB or authority logic |
| WC | no role in read execution; delegation only if an independently justified Agent handoff already exists |
| MO | generation only for semantic candidate production; no authority or identifier selection |
| AG | redacted liveness/latency/error telemetry; no private P&L payload |

Menu/API paths may bypass semantic planning but must call the same EOS owner
handlers. Agent paths may not call an AE-only shadow implementation.

## 10. NSL And Activation Contract

Stage B produces or promotes four versioned READ Skills:

```text
PROJECT.PROJECT.LIST
PROJECT.PROJECT.GET
FINANCE.PROJECT_PNL.LIST
FINANCE.PROJECT_PNL.GET
```

Rules:

1. Exact Project READ `.ns` source must be recovered from the authoritative NSL
   repository and recompiled with the admitted wheel. Existing semantic hashes
   are evidence, not source material.
2. Current `FINANCE.PROJECT_PNL.GET` v1 remains immutable. Temporal input
   requires a versioned Skill/Tool contract and compatibility adapter.
3. `FINANCE.PROJECT_PNL.LIST` receives a new source, schema, semantic hash,
   signed D04 artifact, and owner adapter.
4. Project LIST/GET belong to the D12 Project pack; P&L LIST/GET belong to D04
   Accounting.
5. Product Capability Registry, admission lock, activation lock, rollback
   receipt, Compose/OCI package, and readiness evidence advance together as one
   complete release set.
6. No lock or manifest is edited in place. The next version is derived from
   current repository inventory rather than hardcoded in this document.
7. Rollback disables temporal Agent activation while preserving current menu
   APIs and the currently installed capability set.

## 11. IA Intent And User Projection

The IA contract distinguishes:

| Intent | Typical utterance | Operation |
| --- | --- | --- |
| current Project collection | “내가 참여 중인 프로젝트 보여줘” | `PROJECT.PROJECT.LIST` |
| historical Project collection | “2024년에 참여했던 프로젝트” | `PROJECT.PROJECT.LIST` |
| one Project detail | “VO00D260001 프로젝트 상세” | `PROJECT.PROJECT.GET` |
| P&L collection | “올해 내 프로젝트 손익 목록” | `FINANCE.PROJECT_PNL.LIST` |
| one Project P&L | “VO00D260001 2026년 11월 손익” | `FINANCE.PROJECT_PNL.GET` |

The model may propose intent, Project text, status, and period candidates. The
deterministic admission layer resolves Company calendar, Project Code, subject,
UUID, membership evidence, OA receipt, privacy policy, and capability version.

Ambiguous Project names, unspecified `close`, conflicting dates, or a request
that could mean P&L refresh rather than read must ask a clarifying question.
The UI displays applied status/time filters, currency, accounting period,
watermark/freshness, and omission/suppression explanations in user language.

## 12. Compatibility And Rollback

- Existing current Project menu/API behavior remains available throughout
  implementation.
- Existing `FINANCE.PROJECT_PNL.GET` callers retain the v1 exact-period shape
  until the versioned compatibility adapter passes protected acceptance.
- Existing P&L projection, allocation, journal, and Project tables are reused.
- Existing Stage A history and OA receipts remain authoritative and immutable.
- Rollback selects the prior Product Capability Registry/activation lock and
  rejects temporal Agent intents with `CAPABILITY_NOT_ACTIVE`; it does not
  remove history or mutate accounting data.
- Historical query failure never falls back to current membership or broad
  Tenant visibility.

## 13. Explicit Non-Goals

Stage B does not:

- add Project or P&L WRITE behavior;
- add a historical WRITE mode;
- expose other users' Project history;
- provide executive cross-Project access without a separate current policy;
- infer continuous membership across incomplete history;
- return payroll rows or attachment content;
- implement NVT/portfolio consolidated P&L;
- add full-text Project search;
- use WC as a read queue;
- change the NSL compiler/runtime or admitted wheel; or
- introduce a new database, table, service, process, worker, or queue.

## 14. Acceptance Matrix

| Case | Required outcome |
| --- | --- |
| no filter Project list | current server date/timezone applied and returned |
| active/hold/closing/closed filters | canonical status mapping and stable result |
| ambiguous `close` | clarification; no owner query |
| past year/month/date range | normalized half-open selector and proven historical items only |
| Project Code detail | exact Project returned without public UUID |
| ambiguous Project name | clarification; no first-candidate selection |
| current scope revoked or subject inactive | deny despite historical membership |
| out-of-interval or incomplete evidence | typed denial/omission without identity disclosure |
| Project P&L exact period | full-period membership, privacy, watermark, result hash |
| partial-period membership | `PNL_PERIOD_NOT_FULLY_AUTHORIZED` |
| absent/stale P&L | typed freshness/not-found; no implicit reconcile |
| P&L list | bounded authorized rows only; no denied total count |
| cursor replay | stable authorized ordering under same authority revision |
| authority changed between pages | old cursor rejected; fresh query required |
| menu vs IA | same EOS handler and equivalent post-privacy result hash |
| changed Skill/Tool/lock replay | fail closed; prior release remains active |
| restart | registry/lock/adapters/read receipts recover without duplicate state |
| cross-Tenant/subject/model-supplied authority | denied before candidate disclosure |
| provider unavailable | deterministic menu path remains; IA returns typed semantic-provider failure |
| rollback | temporal Agent capability disabled; current APIs preserved |

## 15. Implementation Slices

### W80-CA00W-B.1: Source And Contract Reconciliation

- audit current EOS Project/P&L handlers, Project READ source provenance,
  active D04 source/registry, accounting-period resolver, and lifecycle evidence;
- freeze selector, list/get request/response, query hash, cursor, and denial
  schemas; and
- stop for a schema/migration decision if Project lifecycle evidence cannot be
  deterministically reconstructed.

### W80-CA00W-B.2: EOS Temporal Project Resolver And Candidate Query

- implement Project-Code-first resolver, membership/lifecycle temporal
  candidate scan, status/date normalization, stable pagination, and evidence;
- preserve current Project API behavior; and
- verify actual EOS PostgreSQL including incomplete pre-foundation lineage.

### W80-CA00W-B.3: OA Bounded Historical Decision Batch

- add a maximum-100 server-only batch over Stage A decisions;
- resolve current authority once while retaining independent evidence receipts;
- reject mixed tenant/subject/action and cross-bound evidence; and
- verify replay, revocation, stale evidence, and restart on actual OA PostgreSQL.

### W80-CA00W-B.4: Temporal Project LIST/GET Owner Handlers

- converge menu/API and Agent calls on the EOS canonical handlers;
- expose bounded Project Code projections and typed omission/freshness metadata;
- add strict AE consumers without WC; and
- run the first Checkpoint Gate.

### W80-CA00W-B.5: Project P&L Period Resolver And LIST/GET Hardening

- add accounting-period normalization and `FINANCE.PROJECT_PNL.LIST`;
- version `FINANCE.PROJECT_PNL.GET` temporal compatibility;
- enforce full-period membership containment, privacy, difference-attack,
  watermark, and no-implicit-reconcile rules; and
- verify actual EOS/OA PostgreSQL.

### W80-CA00W-B.6: NSL Source, Schema, And Artifact Admission

- recover/recompile Project READ sources from the authoritative NSL repository;
- add temporal Project and P&L sources/contracts;
- compile with the admitted wheel and freeze semantic hashes;
- sign D12/D04 artifacts and reject source/hash/tool drift.

### W80-CA00W-B.7: Product Capability Registry And Installed Activation

- publish the next immutable registry/admission/activation/rollback set;
- wire generic AE adapters and existing Agent Runtime worker;
- promote Compose/OCI/readiness without adding a process; and
- run the second Checkpoint Gate.

### W80-CA00W-B.8: IA Temporal Intent And Result Publication

- add current/historical Project and P&L intent profiles;
- implement period/status/name ambiguity and clarification;
- bind session subject and Stage A evidence in AgentContext;
- publish Korean-default owner-safe Workspace results; and
- preserve deterministic fallback when generation is unavailable.

### W80-CA00W-B.9: Protected Live Acceptance And Closure

- run actual EOS/OA/AE PostgreSQL current and historical matrices;
- run menu/IA semantic-equivalence, restart/replay/cursor/rollback acceptance;
- use live generation only after explicit DGX availability confirmation;
- capture authenticated Playwright evidence with `001_` prefixes;
- run Repository Full Gate with existing coverage thresholds; and
- issue the W80-CA00W-B As-Built decision.

## 16. Entry And Exit Gates

Implementation may begin because Stage A is closed. Stage B closes only when:

1. all four operation contracts use the same EOS owner-service handlers;
2. current and historical reads both revalidate fresh OA authority;
3. no P&L amount escapes a fully admitted period and privacy guard;
4. Project READ source provenance and all new semantic hashes are immutable;
5. registry, lock, rollback, Compose, OCI, and readiness agree;
6. actual PostgreSQL, live IA, Playwright, restart/replay, and rollback pass;
7. no fixture/demo/Golden A/M1-specific business value exists in product code;
8. no new process topology or parallel Project/P&L SoR is introduced; and
9. statement and branch coverage floors are not reduced.

## 17. Final Decision

`W80-CA00W-B` is approved for implementation in the order `.1` through `.9`.
The design extends existing owner-service query handlers and the installed
Agent Runtime; it does not create a separate temporal-query service. Stage A
receipts remain authorization evidence, EOS remains the Project/P&L owner, and
NSL remains a deterministic execution language downstream of fresh authority.
