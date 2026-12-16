# NeX MyBee W80-CA00W-A Project Membership History and Historical Authorization Foundation v1.0

## 1. Status And Authority

- Decision date: `2026-12-16`
- Status: `CLOSED_STAGE_B_ENTRY_APPROVED`
- Repository: `nurigitdev/2607_nex_platform`
- Reviewed branch: `codex/mybee-w80-diagnostic-logging`
- Reviewed source commit: `212e629c05391f30c352a1b850a40391aad39991`
- Runtime code changes by this document: completed by `W80-CA00W-A.2` through
  `W80-CA00W-A.4`
- EOS database migration: `2577_eos_project_membership_history` applied and
  protected
- OA database migration: not required; the durable entitlement inbox satisfies
  the admitted retention and completeness contract
- Remote model provider: not required

This controlled amendment is the first of two deliberately separated stages:

1. `W80-CA00W-A` establishes durable temporal membership evidence and fresh
   historical-read authorization.
2. `W80-CA00W-B` may later expose Project discovery and Project P&L through
   owner-service queries, NSL Skills, and IA natural-language routing.

No NSL source, Skill Pack, Product Capability Registry, activation lock,
public Project query, Web surface, or IA prompt profile is changed by this
document. Stage B cannot begin until the Stage A protected Gate is closed.

This amendment supplements and narrows the following authorities:

- W30-CA02 remains authoritative for Project application, business identity,
  lifecycle, and Project Agent synchronization.
- W40-CA01 remains authoritative for EOS membership ownership, OA entitlement
  projection ownership, Project-Code authorization identity, and fail-closed
  synchronization.
- W60-CA01 remains authoritative for Project P&L projection and privacy.
- W80-CA00V remains authoritative for Canonical Owner-Service Operation
  convergence and NSL activation discipline.

## 2. Purpose

The installed product can list Projects in which the current subject has an
ACTIVE `eos_project_member` row. That current-state projection is insufficient
for a long-serving employee who needs to ask, for example:

- which Projects the employee participated in during a prior year;
- which Project was ACTIVE, INACTIVE, CLOSING, or CLOSED at a requested date;
- which Project P&L periods overlap the employee's admitted participation; or
- whether a current denial is caused by revocation, Project lifecycle, stale
  projection, or absence of provable historical membership.

The temporal evidence must be established before an IA or NSL Skill can select
such a query. Otherwise a model-selected date or a mutable current grant could
be mistaken for historical authority.

The purpose of Stage A is therefore to:

1. preserve every post-foundation membership transition as immutable evidence;
2. retain `eos_project_member` and `oa_project_grant` as current projections;
3. admit the existing OA entitlement snapshots as historical evidence where
   their durability and completeness are proven;
4. define a fresh historical-read decision that never revives an old token,
   session, or grant;
5. define deterministic time, replay, backfill, and completeness semantics; and
6. close actual EOS/OA PostgreSQL restart, replay, and cross-Tenant acceptance
   before any NSL activation.

## 3. Explicit Non-Goals

Stage A does not:

- activate `PROJECT.PROJECT.LIST`, `PROJECT.PROJECT.GET`,
  `FINANCE.PROJECT_PNL.LIST`, or `FINANCE.PROJECT_PNL.GET` through a new Skill;
- add an AE, WC, EOS, or OA worker, queue, daemon, image, or process;
- use WC for a read-only Project query;
- expose a browser-controlled `subject_id`, authority snapshot, or history
  evidence reference;
- make historical membership equivalent to current execution authority;
- permit historical WRITE, Project mutation, P&L rebuild, allocation, Posting,
  approval, or membership administration;
- fabricate evidence for a period that cannot be reconstructed; or
- change P&L amount, payroll privacy, difference-attack, or accounting-period
  semantics.

## 4. Source-Backed Current Inventory

| Boundary | Current implementation | Stage A decision |
| --- | --- | --- |
| Current EOS membership | `eos_project_member` has one tenant/Project/subject row with role, ACTIVE/REMOVED status, `valid_from`, `valid_to`, and version | retain as current projection |
| Reactivation | a REMOVED row is updated back to ACTIVE and receives a new `valid_from`; the prior interval is overwritten | append an immutable transition before changing the projection |
| Membership lookup | current Project list joins only ACTIVE membership and has no temporal filter | no query expansion until Stage B |
| Project period | `eos_project` already stores `start_date`, `end_date`, and ACTIVE/INACTIVE/CLOSING/CLOSED | reuse; do not add HOLD as a stored state |
| Project lifecycle evidence | deterministic Project lifecycle events are appended to the existing EOS business operation, idempotency, and outbox structures | reuse only after retention and completeness are proven; do not duplicate lifecycle history by default |
| Current OA entitlement | `oa_project_grant` keeps one current tenant/Project/subject projection and is updated by higher source versions | retain as current decision projection |
| OA entitlement evidence | `oa_project_entitlement_inbox` stores immutable versioned Project snapshots with Project status, complete member set, payload hash, and occurrence time | promote to durable historical evidence after retention and completeness audit |
| Current OA decision | INACTIVE and CLOSED Project grants are denied; CLOSING admits only closure-safe actions | preserve for current operational access |
| Subject authority | OA evaluates current subject, tenant membership, Role/Group scopes, grant status, Project status, and source version | evaluate again for every historical read |

The existing OA inbox is a strong reuse candidate because each event binds the
complete member snapshot, source Project identity, source version, Project
status, occurrence time, and semantic payload hash. Its name does not make it
disposable. Once admitted by this amendment, APPLIED entitlement rows are
durable audit evidence and cannot be removed by ordinary queue/inbox cleanup.

If the implementation audit finds a retention job or schema contract that can
delete these rows before the Project history retention horizon, implementation
must stop. A separate immutable OA history store then requires an explicit
design decision rather than a silent copy.

## 5. Temporal Vocabulary

### 5.1 Stored Project states

The canonical stored states remain:

| Canonical state | User-facing meaning | Historical-read behavior |
| --- | --- | --- |
| `ACTIVE` | active / in progress | current and historical read eligible |
| `INACTIVE` | hold / suspended | read-only historical access may be admitted |
| `CLOSING` | closure work in progress | closure-safe current read and historical read eligible |
| `CLOSED` | closed / completed | read-only historical access may be admitted |

`HOLD` is a user-facing alias for `INACTIVE`; it is not a fifth database state.
An unqualified word such as `close` is not sufficient to choose between
`CLOSING` and `CLOSED`. Stage B must request clarification.

### 5.2 Time intervals

All membership intervals use half-open semantics:

```text
[valid_from, valid_to)
```

An ACTIVE membership has no `valid_to`. Removal at time `T` means the subject
is not a member at `T`. Timestamps are stored as UTC-aware instants. A user
date is resolved in the Tenant/Company business timezone before comparison;
the initial default is `Asia/Seoul` where no narrower admitted Company timezone
exists.

`as_of` is the authoritative time for a point-in-time decision. A date range
matches a membership only when its interval overlaps the normalized range.
Future `as_of` values and inverted ranges fail closed.

Accounting period resolution is deliberately deferred to Stage B. Calendar
month numbers must never be assumed to be accounting period identifiers.

## 6. Normative Decisions

### W80-CA00W-A-ADR-01: Keep Current Projection And Add Immutable History

`eos_project_member` remains the authoritative current membership projection.
It continues to serve current authorization synchronization and operational
queries.

EOS adds one append-only history structure with the logical identity:

```text
eos_project_membership_history
  tenant_id
  membership_history_id UUID
  project_membership_id UUID
  project_id UUID
  subject_id
  event_kind
  member_role
  membership_status
  source_version
  effective_at
  actor_subject_id
  source_event_id UUID
  source_event_hash
  correlation_id
  causation_id
  history_origin
  history_completeness
  recorded_at
```

Admitted `event_kind` values are:

```text
BASELINE_ACTIVE
BASELINE_REMOVED
ADDED
ROLE_CHANGED
REMOVED
REACTIVATED
```

Admitted status values remain `ACTIVE` and `REMOVED`. A role change appends a
new ACTIVE event at the next membership version. A remove event closes the
effective interval. A reactivation opens a new interval and never overwrites
the historical remove event.

The minimum database constraints are:

- primary identity `(tenant_id, membership_history_id)`;
- uniqueness `(tenant_id, project_membership_id, source_version)`;
- exact foreign-key binding to the tenant Project;
- positive monotonically increasing source version;
- valid event/status combinations;
- semantic-hash grammar;
- deterministic subject/time and Project/time indexes; and
- database-level rejection of UPDATE and DELETE.

The history event ID is deterministic from tenant, membership identity, source
version, and event kind. Exact replay with the same hash is a no-op. Reuse of
the identity with changed semantics fails closed.

### W80-CA00W-A-ADR-02: Append History In The Membership Transaction

Every membership mutation performs the following in one EOS transaction:

1. lock and validate the current membership projection;
2. derive the next membership version and immutable history event;
3. append that event;
4. mutate the current `eos_project_member` projection;
5. append or update the existing Project entitlement snapshot outbox boundary;
6. commit all EOS state atomically.

No asynchronous worker reconstructs the authoritative EOS history after the
fact. Outbox delivery remains responsible only for projecting the committed
fact into OA.

Failure to append history causes zero membership mutation. Failure after EOS
commit but before OA ACK leaves the existing authorization synchronization
state pending and recoverable; it does not erase the history event.

### W80-CA00W-A-ADR-03: Reuse Existing Project Lifecycle Evidence

Project state at an instant is derived from the existing deterministic
`PROJECT_LIFECYCLE_CHANGED` event lineage and the current Project projection.
Stage A does not add another Project-state history table.

The implementation audit must prove that the event lineage is retained for at
least the admitted Project-history horizon and is not ordinary publish-residue
eligible for cleanup. If the durable business-operation/idempotency records do
not preserve enough payload to replace a removed outbox row, implementation
must stop for an explicit lifecycle-history persistence decision. It must not
silently promote a transient delivery row into a long-term SoR.

The resolver must verify tenant, Project identity, monotonically increasing
Project version, previous/current state transition, event hash, and occurrence
time. Missing or conflicting lifecycle evidence yields
`HISTORICAL_PROJECT_STATE_UNPROVEN`; it is not repaired by assuming the current
state applied to the past.

### W80-CA00W-A-ADR-04: OA Inbox Is Evidence; OA Grant Is Current Projection

`oa_project_grant` remains mutable current authorization projection and cannot
answer an `as_of` query by itself.

`oa_project_entitlement_inbox` is admitted as the primary OA historical
evidence source when all of the following hold:

- the row is APPLIED;
- tenant, Project code, source Project UUID, and source version match EOS;
- the payload hash validates the exact stored payload;
- the payload contains the complete admitted member snapshot;
- event ordering has no source-version gap required by the requested instant;
- retention covers the requested period; and
- reconciliation has not marked the Project lineage divergent.

Historical evidence does not restore an expired token, revoked session,
inactive account, or old global scope. It proves only that the Project snapshot
had the stated members, roles, and state at that source version.

### W80-CA00W-A-ADR-05: Fresh Authority Plus Historical Evidence

The canonical read actions remain:

```text
project:project:read
project:pnl:read
```

Stage A does not create broad replacement scopes. Instead the OA Project
decision request gains an explicit server-only temporal mode:

```text
temporal_mode = CURRENT | HISTORICAL_SELF
as_of
membership_evidence_ref
membership_evidence_hash
minimum_source_version
```

`HISTORICAL_SELF` is admitted only for the two read actions above. Any WRITE,
approval, Posting, allocation, reconciliation, membership mutation, or Project
state change with historical mode is rejected before business execution.

The historical decision requires all of the following:

1. the current OA subject exists and is ACTIVE;
2. current Tenant membership is ACTIVE;
3. the current effective authorization still contains the corresponding read
   scope;
4. EOS proves that the same subject held an admitted Project role at `as_of`;
5. OA historical snapshot evidence agrees with the EOS evidence;
6. Project lifecycle evidence proves the Project state at `as_of`;
7. the requested read range does not exceed the proven membership interval;
8. tenant and Project-Code bindings match exactly; and
9. the applicable P&L privacy guard admits the result when the action is
   `project:pnl:read`.

The baseline policy allows a former Project member to read only the historical
range overlapping that subject's proven membership. A broader full-lifecycle
read requires a separately admitted current privileged policy and is not
inferred from a former OWNER or MANAGER role.

### W80-CA00W-A-ADR-06: Browser And Model Cannot Supply Authority

The authenticated owner-service composition binds `tenant_id` and
`requester_subject_id` from the current session/AgentContext. Browser payloads,
raw prompts, model candidates, and NSL inputs cannot replace those values.

The future Stage B model may propose only bounded business filters such as
Project Code, Project status, year, month, or date range. The owner service
resolves time, membership, authority, and internal UUIDs.

## 7. Backfill And Completeness

Historical evidence must not be invented during migration.

The backfill order is:

1. replay retained, hash-valid EOS Project entitlement snapshot events into
   membership history in source-version order where available;
2. cross-check the matching OA entitlement inbox rows without performing a
   cross-database mutation transaction;
3. for remaining ACTIVE current rows, append one `BASELINE_ACTIVE` event at
   the stored `valid_from`;
4. for remaining REMOVED rows, append `BASELINE_ACTIVE` at `valid_from` and
   `BASELINE_REMOVED` at `valid_to`; and
5. mark whether the provable lineage is complete from Project creation or only
   from the foundation/backfill boundary.

`history_origin` is `LIVE` or `BACKFILL`. `history_completeness` is:

```text
COMPLETE
COMPLETE_FROM_FOUNDATION
PARTIAL_PRE_FOUNDATION
```

If a membership was removed and reactivated before Stage A and no retained
snapshot proves the earlier interval, that interval remains
`PARTIAL_PRE_FOUNDATION`. A query for the unproven period fails closed with a
typed insufficiency result; it does not infer continuous membership.

Backfill is restart-safe and idempotent. A changed replay under an existing
history identity is terminal conflict evidence.

## 8. Historical Decision Receipt

An admitted historical decision returns a bounded receipt containing:

```text
decision_schema_version
decision = ALLOW | DENY
decision_mode = HISTORICAL_SELF
tenant_id
subject_id
project_code
action
as_of
historical_project_role
project_state_at_time
membership_interval_from
membership_interval_to
membership_source_version
membership_evidence_ref/hash
oa_snapshot_ref/hash
current_authorization_revision
privacy_policy_ref              # P&L only
reason_code
decided_at
```

The receipt contains no JWT, password, session secret, raw prompt, payroll row,
private attachment, or P&L amount. It is evidence of one authorization
decision, not a reusable bearer credential.

Required denial reasons include:

```text
SUBJECT_INACTIVE
TENANT_MEMBERSHIP_INACTIVE
CURRENT_READ_SCOPE_MISSING
HISTORICAL_MEMBERSHIP_NOT_FOUND
HISTORICAL_MEMBERSHIP_INCOMPLETE
HISTORICAL_PROJECT_STATE_UNPROVEN
OA_HISTORY_MISSING
OA_HISTORY_DIVERGED
PROJECT_ROLE_INSUFFICIENT
PENDING_ENTITLEMENT_SYNC
CROSS_TENANT_DENIED
FUTURE_AS_OF_DENIED
HISTORICAL_WRITE_DENIED
PRIVACY_POLICY_DENIED
```

## 9. Reconciliation And Operations

Stage A extends the existing Project authorization reconciliation boundary; it
does not create a second reconciler.

For a tenant/Project/version, reconciliation compares:

- EOS current membership projection;
- EOS append-only membership history;
- EOS entitlement snapshot outbox payload and hash;
- OA entitlement inbox payload and hash; and
- OA current grant projection.

Repair may replay a committed EOS entitlement snapshot to OA or rebuild the
current OA grant projection from admitted snapshots. Repair cannot edit or
delete EOS history, rewrite an OA inbox payload, fabricate a missing member, or
turn an incomplete historical interval into complete evidence.

Operational metrics and diagnostics must distinguish:

- current projection lag;
- historical evidence incompleteness;
- EOS/OA semantic divergence;
- replay conflict;
- denied historical request; and
- privacy denial.

No Project, subject, raw payload, or private amount is emitted as an unbounded
metric label.

## 10. Migration And Rollout Policy

### 10.1 EOS

One additive EOS migration is expected for the immutable membership history,
indexes, and update/delete protection. The implementation Slice assigns the
next free migration number from the actual repository inventory; this document
does not reserve a hardcoded number.

The migration must be admitted against actual `nex_eos_test` PostgreSQL and
must prove:

- fresh install;
- upgrade from the current head;
- idempotent migration replay;
- backfill restart;
- current table/write compatibility;
- immutable history trigger behavior; and
- index/query-plan suitability for subject/date and Project/date resolution.

### 10.2 OA

No OA migration is planned because `oa_project_entitlement_inbox` already
stores immutable complete Project snapshots. Implementation must first prove
retention, indexing, and payload completeness. An OA schema change requires a
stop and explicit amendment if that proof fails.

### 10.3 Rollout And rollback

Rollout order is:

1. EOS schema and history writer dark activation;
2. backfill and reconciliation report;
3. OA temporal evidence reader;
4. historical decision in deny-only shadow mode;
5. protected allow/deny acceptance; and
6. Stage A Gate closure.

Rollback disables historical decision admission and returns to current-only
authorization. It does not drop or mutate appended history. Current Project
operations continue to use the existing projections.

## 11. Security And Privacy Invariants

- Historical evidence never bypasses current account or Tenant status.
- Current read scope is required even when historical membership is proven.
- Historical mode is limited to Project metadata and privacy-protected P&L
  reads.
- A removed member cannot read periods outside the proven membership interval.
- Current Project mutation and accounting execution remain bound to current
  ACTIVE/CLOSING policy and fresh OA authority.
- Cross-Tenant lookup is denied before history resolution.
- Project UUID remains internal; receipts and user-facing errors use Project
  Code.
- P&L history retains payroll suppression and difference-attack guards.
- No binary evidence, attachment, raw prompt, plan, token, or secret enters the
  membership or OA history structures.
- Database administrators cannot silently update or delete admitted EOS
  membership history through ordinary application credentials.

## 12. Implementation Slices

### W80-CA00W-A.1: Temporal Contract And Migration-Fit Audit

- freeze event, interval, completeness, and receipt schemas;
- refresh EOS/OA migration heads and table/index inventory;
- prove OA inbox retention and complete-snapshot suitability;
- prove Project lifecycle event retention and reconstruction suitability;
- inventory existing entitlement/lifecycle events for backfill; and
- stop for an EOS or OA schema decision if either reuse boundary is unsafe.

### W80-CA00W-A.2: EOS Immutable Membership History And Backfill

- add the append-only EOS history structure and immutability protection;
- append history in add, batch-add, remove, role-change, and reactivation
  transactions;
- implement evidence-first/current-projection fallback backfill;
- expose an internal repository resolver for point/range membership evidence;
- retain current API behavior; and
- verify actual EOS PostgreSQL migration, replay, and restart.

### W80-CA00W-A.3: OA Historical Entitlement Evidence Resolver

- admit durable OA inbox snapshots for temporal evidence;
- validate payload hash, source version, complete member set, and Project state;
- compare EOS evidence without copying EOS business state into OA manually;
- return typed missing, incomplete, and divergent outcomes; and
- preserve `oa_project_grant` as the current projection.

### W80-CA00W-A.4: Fresh Historical-Read Authorization Decision

- add server-only `HISTORICAL_SELF` decision mode;
- combine current subject/Tenant/read scope with EOS and OA historical
  evidence;
- deny every historical WRITE and out-of-interval read;
- apply P&L privacy when requested; and
- issue hash-bound decision receipts and audit evidence.

### W80-CA00W-A.5: Protected PostgreSQL Gate And Stage-B Entry Decision

- execute the temporal transition and denial matrix on actual EOS/OA
  PostgreSQL;
- prove restart, replay, concurrency, event ACK loss, stale version, authority
  revocation, and cross-Tenant denial;
- prove zero mutation on denied requests and zero test residue;
- record coverage without reducing existing service thresholds; and
- issue the explicit decision to begin or block `W80-CA00W-B`.

## 13. Acceptance Matrix

| Case | Required outcome |
| --- | --- |
| new ACTIVE membership | current projection and one immutable history event commit atomically |
| exact add replay | no duplicate history or entitlement event |
| changed add replay | conflict and zero mutation |
| role change | prior role remains historical; next version becomes current |
| removal | interval closes and current grant revokes |
| reactivation | new interval opens without deleting the prior interval |
| Project ACTIVE -> INACTIVE | current execution denied; admitted historical read remains possible |
| Project CLOSING | closure-safe current reads and temporal evidence remain distinct |
| Project CLOSED | execution denied; admitted historical read remains possible |
| user suspended now | historical read denied despite past membership |
| current read scope revoked | historical read denied despite past membership |
| out-of-interval period | denied without Project or P&L disclosure |
| incomplete pre-foundation interval | typed insufficiency; no fabricated allow |
| EOS/OA version or hash drift | fail closed and reconciliation evidence |
| OA ACK loss/restart | replay converges to one current projection and one immutable inbox event |
| concurrent membership changes | one admitted version order; loser retries or conflicts |
| cross-Tenant subject/Project | denied before evidence disclosure |
| historical P&L decision | privacy guard and difference-attack policy remain active |
| denied historical WRITE | zero business mutation and typed denial |
| rollback | historical admission disabled; current Project operations remain available |

## 14. Stage A Exit Gate

Stage A is complete only when all of the following are true:

1. EOS membership history is immutable, versioned, backfilled, and queryable by
   subject/Project/time.
2. Current membership APIs and OA synchronization remain regression-compatible.
3. OA entitlement inbox durability and snapshot completeness are proven.
4. Historical decisions revalidate current subject, Tenant, and read scope.
5. Historical WRITE and out-of-interval reads fail closed with zero mutation.
6. Actual EOS/OA PostgreSQL migration, restart, replay, concurrency, and
   cross-Tenant tests pass.
7. Existing statement and branch coverage floors are maintained.
8. The Gate records completeness limits for pre-foundation data rather than
   hiding them.
9. No NSL, registry, prompt, Web, new process, or new queue is activated.

## 15. Stage B Handoff

After Stage A closes, `W80-CA00W-B` may implement:

- temporal `PROJECT.PROJECT.LIST` and `PROJECT.PROJECT.GET` owner-service
  queries;
- set-based `FINANCE.PROJECT_PNL.LIST` and reuse of
  `FINANCE.PROJECT_PNL.GET`;
- status, current-date, year, month, and date-range normalization;
- D12/D04 NSL sources, signed Skill Pack, Product Capability Registry, and
  activation/rollback lock;
- IA ambiguity and clarification behavior; and
- live provider, PostgreSQL, Playwright, and Repository Full Gate evidence.

Stage B consumes the Stage A decision receipt. It cannot implement a parallel
membership table, browser-side authority filter, model-selected subject, or
NSL-local historical authorization rule.

## 16. Final Decision

The two-stage progression is approved:

```text
durable membership history
  -> durable OA entitlement evidence
  -> fresh historical-read decision
  -> protected Stage A Gate
  -> owner-service temporal query
  -> NSL/IA activation in Stage B
```

This order keeps model and Skill behavior downstream of deterministic business
history and fresh authorization. It also gives current Project operations an
immediate rollback path if historical-read admission must be disabled.

## 17. Implementation Closure And Stage-B Entry Decision

Stage A closed on `2026-12-16` with the following evidence:

- EOS current membership and immutable temporal history commit in one
  transaction, including add, role change, removal, and reactivation.
- OA keeps `oa_project_grant` as the current projection and resolves historical
  evidence from admitted immutable entitlement snapshots.
- The protected `HISTORICAL_SELF` decision revalidates current subject,
  membership, and read scope; historical WRITE, future time, out-of-interval,
  stale, divergent, and cross-Tenant requests fail closed.
- Actual `nex_eos_test` and `nex_oa_test` migrations and the protected temporal
  matrix passed in disposable schemas with zero residue.
- Stage A focused matrix: `79 passed`.
- OA Slice Gate: `1433 passed, 15 skipped`; statement `96.52%`, branch
  `94.83%`.
- EOS Slice Gate retained the W80-CA00W-A.2 result: `3283 passed, 89 skipped`;
  statement `96.72%`, branch `94.47%`.

Known pre-foundation partial intervals remain typed insufficiency rather than
fabricated authority. `W80-CA00W-B` entry is approved. This approval does not
activate an NSL Skill, Product Capability, IA profile, public Web route, new
worker, process, queue, or database table.
