# NeX MyBee W80-CA00Y-A Append-Only Organization, Membership, and Leadership History Foundation v1.0

## 1. Status And Authority

- Decision date: `2026-12-20`
- Status: `IMPLEMENTED_VERIFIED_STAGE_A_CLOSED`
- Repository: `nurigitdev/2607_nex_platform`
- Reviewed branch: `codex/mybee-w80-diagnostic-logging`
- Entry baselines: `W80-CA00M`, `W80-CA00N`, `W80-CA00T`,
  `W80-CA00W-A`, `W80-CA00W-B`, and `W80-CA00V`
- Database migration: required in EOS
- New service, process, worker, queue, daemon, or OCI image: prohibited
- Public Web or NSL activation: prohibited in Stage A
- Remote model provider: not required

This controlled amendment establishes the historical organization evidence
required before organization-scoped Project, proposal, Voucher, and P&L READ
operations may be activated. It keeps the existing EOS organization tables as
the current operational projection and adds immutable history for organization
structure, organization membership, and leadership assignment.

Historical leadership evidence never restores an old permission. Every read
must separate the current authorization time from the historical observation
time and must revalidate the current OA identity, Tenant, scope, and active
leadership assignment before historical organization evidence is resolved.

Implementation closed on `2026-12-20` through `W80-CA00Y-A.1~A.7`.
Migrations `2579_eos_organization_history` and
`2580_eos_organization_history_writer_guard` establish immutable history and
require each current-projection INSERT/UPDATE to commit with a matching typed
history version. Actual isolated EOS/OA PostgreSQL gates, restart/replay,
concurrency, revocation, receipt, immutability, zero-business-mutation, and
zero-residue checks passed. Stage B is admitted only for the current typed
hierarchy and receipt contract; organization split/merge succession remains
unsupported and must fail closed as unproven lineage.

## 2. Product Goal

The platform must eventually answer questions such as:

```text
Which Projects involved the people who belonged to my team in 2024?
Which proposals did members of my group submit during 2024?
Show the Vouchers submitted by a specific member of my team at that time.
```

These questions cannot be answered safely from the current organization
projection alone. The system must be able to prove, for an admitted historical
instant:

- which organization units existed;
- how those units were connected;
- which subjects belonged to each unit;
- which subject held a leadership position;
- whether the evidence is complete for the requested time; and
- whether the current caller is still authorized to make the read now.

Stage A provides only that deterministic historical foundation. Stage B,
`W80-CA00Y-B`, may later activate organization-scoped owner-service handlers,
NSL READ Skills, IA intent profiles, and user-facing results.

## 3. Explicit Non-Goals

Stage A does not:

- activate or revise a natural-language Skill;
- add Project, proposal, Voucher, or P&L query behavior;
- let a browser, model, prompt, or NSL source select a Tenant, subject UUID,
  organization UUID, or leadership receipt;
- use historical leadership as current authorization;
- copy the EOS organization graph into OA as a second source of truth;
- add a generic business queue, worker, process, or scheduler;
- create a broad administrator bypass for organization-scoped reads;
- infer predecessor or successor identity across an unproven organization
  split, merge, or replacement;
- fabricate pre-foundation organization structure from the current row; or
- make employee contact or payroll data part of organization history.

Employee display labels may be resolved from the current admitted employee
directory for presentation. A historical display-name claim requires separate
identity-history evidence and is not implied by this amendment.

## 4. Source-Backed Current Inventory

| Boundary | Current state | Stage-A decision |
| --- | --- | --- |
| organization current projection | `eos_org_unit` stores PART, TEAM, GROUP, and COMPANY with current parent, status, effective fields, and version | retain as the current operational projection |
| membership current projection | `eos_org_membership` stores PRIMARY/SECONDARY subject membership with effective fields and version | retain for current administration and current authority resolution |
| leadership definition | `eos_position` binds PART_LEAD, TEAM_LEAD, GROUP_LEAD, CEO, or CHAIRMAN to one organization unit | treat position identity and type as stable; replacement uses a new identity when semantics change |
| leadership current projection | `eos_position_assignment` stores the assigned OA principal, effective fields, status, and version | retain for current leadership resolution |
| organization revision | organization name, parent, status, and version are updated in place | append an immutable unit-history event in the same transaction before current projection update |
| membership transition | status and version are updated in place; transition does not preserve a prior snapshot as an immutable row | append membership history atomically and close/open temporal intervals deterministically |
| leadership transition | assignment status and version are updated in place; prior assignment semantics are not an immutable event stream | append assignment history atomically |
| current organization lookup | EOS resolves current subject Company and current leadership ancestry from current/effective rows | retain for current operations; do not use as historical proof |
| OA authority | OA owns current identity, account/session status, and effective authorization | revalidate at authorization time; do not derive historical roster from OA grants |
| Project membership history | `eos_project_membership_history` already provides deterministic event identity, source-version uniqueness, replay checking, origin/completeness, and temporal reduction | reuse the pattern and shared helpers where semantics match |
| Project historical decision | `HISTORICAL_SELF` combines fresh authority with immutable Project evidence | reuse the dual-time security principle, not the Project-specific receipt or event taxonomy |

The source audit must enumerate every writer of the three current projections,
including administration APIs, provisioning, seed/bootstrap paths, migration
backfill, tests, and any direct repository use. A writer that can mutate the
projection without appending admitted history blocks Stage A closure.

## 5. Temporal And Authority Vocabulary

### 5.1 Two independent times

The contract separates:

```text
authorization_time = when the current caller is authorized
observation_time   = the historical instant being observed
```

`authorization_time` is always current server time for a new request. OA and
EOS must prove that the caller is active and currently holds the required read
scope and leadership assignment.

`observation_time` selects one immutable organization graph and roster. It
does not restore an expired token, revoked scope, inactive account, or former
leadership assignment.

### 5.2 Interval semantics

All admitted temporal intervals use half-open semantics:

```text
[valid_from, valid_to)
```

An open current interval has no `valid_to`. A transition at instant `T` closes
the prior interval before `T` is admitted as the next interval's start. Future
observation times and invalid ranges fail closed.

### 5.3 Query meanings

The following questions are not equivalent:

```text
CURRENT_ROSTER + HISTORICAL_BUSINESS_PERIOD
HISTORICAL_ROSTER + HISTORICAL_BUSINESS_PERIOD
HISTORICAL_ROSTER + CURRENT_BUSINESS_PERIOD
```

Stage B must preserve that distinction in typed selectors. Stage A provides
the historical roster evidence only; it does not choose a business period.

### 5.4 Stable organization identity

A historical graph follows stable `org_unit_id` identity. Rename and reparent
events retain the identity. A split, merge, deletion/recreation, or replacement
with a new identity is not treated as continuous unless a separately admitted
successor/predecessor contract proves that relationship.

When continuity is unproven, resolution returns
`HISTORICAL_ORG_LINEAGE_UNPROVEN`. It must not match units only by name or code.

## 6. Change Event Inventory

### 6.1 Organization unit events

Admitted unit-history events are:

```text
BASELINE_ACTIVE
BASELINE_INACTIVE
CREATED
REVISED
REPARENTED
STATUS_CHANGED
```

One event contains the complete admitted unit snapshot for its source version:
unit identity and code, name, type, parent identity, status, effective interval,
source version, actor, event identity/hash, correlation/causation, origin,
completeness, and recorded time.

A revision that changes name and parent in one command remains one source
version and one immutable event whose changed-field set records both changes.
The event taxonomy describes the primary transition; the snapshot defines the
complete semantics.

### 6.2 Organization membership events

Admitted membership-history events are:

```text
BASELINE_ACTIVE
BASELINE_INACTIVE
ASSIGNED
REVISED
ENDED
REACTIVATED
```

The complete snapshot includes organization membership identity, organization
unit identity, principal reference, PRIMARY/SECONDARY kind, status, effective
interval, and source version.

An employee transfer is represented by the correlated end of the prior
membership and assignment of the next membership. Stage A does not invent a
single cross-row `TRANSFERRED` fact when the authoritative commands are two
independent mutations.

### 6.3 Leadership assignment events

Admitted leadership-history events are:

```text
BASELINE_ACTIVE
BASELINE_INACTIVE
ASSIGNED
ENDED
REACTIVATED
```

The complete snapshot includes position assignment identity, position identity,
position type, organization unit identity, OA principal reference, status,
effective interval, and source version.

Leadership history is observation evidence. It is not an authorization grant.
The current caller must still pass current OA and current EOS leadership checks.

## 7. History Persistence Decision

### W80-CA00Y-A-ADR-01: Keep Current Projections And Add Typed History

EOS adds three typed append-only structures:

```text
eos_org_unit_history
eos_org_membership_history
eos_position_assignment_history
```

Separate typed tables are preferred over one generic JSON event table because
the historical resolver requires deterministic Tenant, subject, unit, parent,
position, effective-time, and source-version indexes. A common Python helper
may provide deterministic event IDs, semantic hashes, replay validation,
origin/completeness validation, and immutable append behavior.

Each history structure contains at least:

```text
tenant_id
history_id
source_entity_id
event_kind
source_version
valid_from
valid_to
effective_at
actor_subject_id
source_event_id
source_event_hash
correlation_id
causation_id
history_origin
history_completeness
recorded_at
```

It also stores the typed snapshot fields required for its aggregate.

### W80-CA00Y-A-ADR-02: Reuse Project History Mechanics, Not Semantics

The following Project membership history mechanics are reusable:

- deterministic event identity derived from Tenant, source identity, source
  version, event kind, and effective instant;
- semantic SHA-256 source-event hash;
- uniqueness by Tenant, source identity, and source version;
- exact replay as a no-op and changed replay as a conflict;
- `LIVE/BACKFILL` origin;
- `COMPLETE`, `COMPLETE_FROM_FOUNDATION`, and
  `PARTIAL_PRE_FOUNDATION` completeness;
- append and current-projection mutation in one transaction;
- point/range temporal reduction;
- deterministic indexes; and
- database-level UPDATE/DELETE rejection.

The following Project-specific semantics are not reused:

- Project member roles and Project lifecycle events;
- OA Project entitlement inbox as organization history;
- Project Code as organization identity;
- `HISTORICAL_SELF` as the final organizational scope mode; and
- assumptions that one subject/Project interval is equivalent to a temporal
  organization graph.

### W80-CA00Y-A-ADR-03: Database-Level Immutability

Application repositories expose append and read operations only. The migration
adds database-level guards that reject UPDATE and DELETE against all three
history tables for the application role.

Required constraints include:

- primary identity `(tenant_id, history_id)`;
- uniqueness `(tenant_id, source_entity_id, source_version)`;
- valid event/status combinations;
- positive source version;
- valid half-open interval fields;
- semantic hash grammar;
- Tenant-safe foreign-key bindings where the current source identity remains
  durable;
- unit/time and parent/time indexes;
- membership subject/time and unit/time indexes; and
- leadership principal/time, position/time, and unit/time indexes.

The migration identifier is selected from the repository migration inventory
at implementation time. A hard-coded expected head is prohibited.

## 8. Atomic Writer And Replay Contract

Every admitted mutation performs the following in one EOS transaction:

1. authenticate the caller and validate Tenant authority;
2. lock and validate the current projection and expected version;
3. derive the next complete snapshot and deterministic history event;
4. append the history event;
5. mutate or insert the current projection;
6. append any existing domain outbox/audit boundary required by that command;
7. commit all EOS state atomically.

Failure to append history causes zero current-projection mutation. Failure
after commit but before a downstream ACK is recovered through the existing
outbox/idempotency boundary and never removes the committed history.

All writers must carry a server-derived actor and stable correlation/causation
identity. A browser-supplied actor, event hash, history origin, completeness,
or source version is rejected.

Concurrent changes admit one next source version. A loser retries from the new
projection or receives a typed version conflict. It cannot append a second
meaning for the same source version.

## 9. Backfill And Completeness

Backfill creates deterministic baseline events from the current projections.
It never claims that the current row accurately describes the entire period
since its stored `effective_from` value when in-place revisions may have
changed its parent, status, membership, or assignment semantics.

Completeness is classified as:

```text
COMPLETE
COMPLETE_FROM_FOUNDATION
PARTIAL_PRE_FOUNDATION
```

Rules are:

- a live event written after the foundation migration is `COMPLETE`;
- a baseline whose earlier changes are fully proven by admitted immutable
  audit evidence may be `COMPLETE_FROM_FOUNDATION`;
- an existing current row without complete immutable predecessor evidence is
  `PARTIAL_PRE_FOUNDATION`;
- current parent, membership, or leader values are never projected backward
  to fill a historical gap;
- exact backfill replay is a no-op;
- changed backfill replay fails closed; and
- the backfill report records counts by aggregate, status, completeness, and
  earliest proven instant.

An observation before the earliest complete instant returns typed
`HISTORICAL_ORGANIZATION_EVIDENCE_INCOMPLETE`. The resolver cannot silently
fall back to the current organization snapshot.

## 10. Historical Organization Resolver

EOS provides a server-only temporal resolver that can derive, at one admitted
`observation_time`:

- the organization unit snapshot;
- the ancestor chain;
- the descendant subtree;
- direct or descendant PRIMARY/SECONDARY roster according to policy;
- leadership position assignments;
- completeness and divergence state; and
- deterministic graph and roster digests.

The resolver applies all unit, membership, and leadership events at or before
the observation instant using source-version order. It validates:

- one semantic snapshot per source version;
- no conflicting open interval for the same identity;
- no organization cycle;
- a bounded hierarchy depth;
- Tenant consistency across every node and edge;
- stable root organization identity;
- no missing version required to prove the requested snapshot; and
- no principal or organization identity supplied by the model or browser.

The first closure supports point-in-time resolution. A date-range roster is a
bounded union of admitted point/interval overlaps and must expose that a subject
joined or left during the range; it cannot flatten changing membership into a
single unqualified current roster.

Deterministic ordering uses organization path, membership kind, principal
identity, and source identity. Large rosters use opaque query-bound cursor
pagination. Offset pagination over a changing graph is prohibited.

## 11. Current Authorization Plus Historical Observation Receipt

### W80-CA00Y-A-ADR-04: Historical Evidence Is Not A Bearer Grant

The request flow is:

1. OA evaluates the current subject, Tenant, account/session state, and
   required read scope at `authorization_time`.
2. EOS verifies the current leadership assignment and derives the allowed
   current root organization identity.
3. EOS resolves that stable root identity at `observation_time` from immutable
   history.
4. EOS emits a short-lived, query-bound organization observation receipt that
   references the fresh OA decision hash.
5. The owner-service handler consumes that receipt for the one admitted query.

The observation receipt is not reusable as a login token or general
authorization grant. It cannot authorize mutation and cannot be supplied by a
browser, prompt, provider, Agent plan, or NSL input.

The canonical receipt contains at least:

```text
schema_version
tenant_id
actor_subject_id
authorization_time
observation_time
scope_kind
current_leadership_position_type
current_leadership_assignment_ref
root_org_unit_id
root_org_unit_code
oa_current_authority_hash
organization_graph_digest
roster_digest
roster_count
history_completeness
query_digest
issued_at
expires_at
receipt_hash
```

Raw contact data and an unbounded roster are not embedded in the receipt.
Subject identities are resolved inside the protected owner boundary and are
returned only by a separately authorized product projection.

### 11.1 Current-leader rule

A former team or group leader cannot query historical organization data merely
because history proves the former assignment. A current leader can query only
the scope admitted by current authority policy.

When a current organization identity did not exist at the requested historical
instant, or its continuity is unproven, the request fails closed or asks for an
explicit admitted organization/time clarification. Name matching is never used
to fabricate continuity.

### 11.2 Revocation rule

Account suspension, session revocation, leadership removal, Tenant status
change, or current read-scope removal invalidates a new historical request
immediately. A short-lived receipt already issued before a change must be
rejected when the consuming boundary requires fresh authorization or when its
expiry/freshness budget has elapsed.

## 12. Service And API Boundary

EOS remains the organization and leadership SoR. OA remains the current
identity and authorization SoR. Neither service becomes a duplicate of the
other.

Stage A may add protected internal operations for:

```text
ORGANIZATION.HISTORY.RESOLVE
ORGANIZATION.ROSTER.RESOLVE
ORGANIZATION.LEADERSHIP.RESOLVE
```

These names describe internal canonical owner-service handlers, not new
processes. They execute in the existing EOS API deployment and are called only
with admitted service trust and a fresh OA decision.

No public AE facade, Web route, IA intent, capability registry entry, or NSL
artifact is activated in Stage A. Test-only direct SQL may inspect evidence but
cannot create product state.

## 13. Migration, Rollout, And Rollback

Rollout order is:

1. source-writer inventory and contract freeze;
2. history schema and database immutability guards;
3. writer integration under a dark history-write profile;
4. backfill and completeness report;
5. temporal resolver and deny-only comparison against current lookups;
6. current-authority and observation-receipt integration;
7. protected PostgreSQL acceptance; and
8. explicit `W80-CA00Y-B` entry decision.

Rollback disables historical resolution and receipt admission. It does not
drop or mutate appended history and does not disable existing current
organization administration, approval routing, or Project operations.

Migration and deployment startup fail closed when:

- a required history table or immutability trigger is absent;
- the code/history schema versions disagree;
- an admitted writer bypasses history append;
- backfill reports semantic conflicts; or
- the resolver cannot validate its history completeness boundary.

## 14. Security And Privacy Invariants

- Current authorization and historical observation are always separate.
- Historical leader evidence never grants current access.
- OA account, session, Tenant, and read scope are fresh at request time.
- EOS current leadership authority is fresh at request time.
- Browser, Web, IA, model, NSL, and provider cannot supply trusted subject,
  Tenant, organization, receipt, completeness, or history fields.
- Cross-Tenant graph traversal is denied before any roster disclosure.
- List authority does not automatically grant Project detail, P&L, proposal
  attachment, Voucher line, payroll, contact, or other confidential detail.
- Organization history contains references and safe typed metadata, not raw
  prompt, plan, attachment, binary evidence, payroll, token, or secret data.
- Difference-attack and payroll privacy protections remain mandatory when a
  later P&L operation consumes the receipt.
- Missing or partial history produces typed insufficiency, never fabricated
  current-state fallback.
- Historical resolution is read-only and produces zero business mutation.
- Ordinary application credentials cannot update or delete history rows.

## 15. Implementation Slices

### W80-CA00Y-A.1: Writer Inventory And Temporal Contract Freeze

- enumerate organization unit, membership, position, and assignment writers;
- freeze event taxonomies, interval semantics, source-version identity, and
  dual-time authority rules;
- compare reusable Project membership history helpers and Project-specific
  assumptions;
- inspect OA audit/current-authority evidence and EOS writer transaction fit;
- refresh migration and index inventory dynamically; and
- stop for a narrower persistence decision if a writer cannot join the EOS
  transaction.

### W80-CA00Y-A.2: Append-Only History Migration And DB Protection

- add the three typed history structures;
- add constraints, temporal indexes, and UPDATE/DELETE rejection;
- add common deterministic event/hash/replay helpers;
- verify migration upgrade, restart, and rollback behavior on actual EOS
  PostgreSQL; and
- retain current projection schemas and APIs.

### W80-CA00Y-A.3: Atomic Current-Projection And History Writers

- integrate create, revise, assign, end, and reactivate paths;
- append history and update current state in one transaction;
- preserve correlation, causation, actor, and existing outbox/audit evidence;
- reject bypass writers and changed replay; and
- verify concurrent version changes and zero mutation on append failure.

### W80-CA00Y-A.4: Baseline Backfill And Completeness Admission

- backfill current units, memberships, and leadership assignments;
- classify evidence as complete or partial without projecting current values
  backward;
- persist and report earliest proven instants;
- make backfill restart-safe and idempotent; and
- fail closed on identity, version, interval, or semantic-hash conflict.

### W80-CA00Y-A.5: As-Of Graph, Roster, And Leadership Resolver

- reconstruct unit ancestry and descendants at an observation instant;
- resolve direct and descendant rosters with explicit membership-kind policy;
- resolve leadership assignment as observation evidence;
- return graph/roster digests, completeness, and typed insufficiency;
- add bounded deterministic cursor behavior; and
- verify rename, reparent, transfer, leadership replacement, and partial
  pre-foundation cases.

### W80-CA00Y-A.6: Fresh Authority And Observation Receipt

- obtain a fresh OA current-authority decision;
- verify current EOS leadership and admitted root scope;
- bind the current decision to historical EOS evidence and query digest;
- issue and verify the short-lived hash-bound receipt;
- deny former leaders, revoked scopes, suspended users, stale receipts, and
  cross-Tenant requests; and
- prove the receipt cannot authorize WRITE or unrelated READ operations.

### W80-CA00Y-A.7: Protected PostgreSQL Gate And Stage-B Entry

- execute the full transition, replay, concurrency, restart, and denial matrix
  on actual EOS/OA PostgreSQL;
- prove DB-level immutability and no history bypass;
- verify zero business mutation and zero test residue;
- retain existing EOS/OA regression and coverage floors;
- record completeness limits and unresolved split/merge lineage explicitly;
  and
- issue the explicit allow/block decision for `W80-CA00Y-B`.

## 16. Acceptance Matrix

| Case | Required outcome |
| --- | --- |
| new organization unit | current projection and one immutable CREATED event commit atomically |
| exact create replay | no duplicate current row or history event |
| changed create replay | conflict and zero mutation |
| rename | old name remains in history; current projection advances one version |
| reparent | old parent remains provable; historical subtree changes only at the effective instant |
| unit deactivation | current traversal excludes it; admitted prior observation remains resolvable |
| employee assignment | current membership and immutable ASSIGNED event commit atomically |
| PRIMARY transfer | prior interval closes and next membership opens with shared correlation evidence |
| SECONDARY membership | included only when requested policy admits it |
| membership end/reactivation | prior interval remains immutable; new interval does not overwrite it |
| leader assignment | assignment and immutable leadership event commit atomically |
| leader replacement | old leader remains historical; current resolver selects only the new leader |
| former leader request | denied despite historical leadership evidence |
| current leader historical observation | allowed only for the current admitted root and complete historical evidence |
| current scope revoked | denied despite valid historical organization evidence |
| user suspended or session revoked | denied before roster disclosure |
| organization did not yet exist | typed not-found or unproven-lineage result, never name-based substitution |
| split/merge without lineage contract | `HISTORICAL_ORG_LINEAGE_UNPROVEN` |
| pre-foundation partial evidence | typed insufficiency; no current-snapshot fallback |
| concurrent writer race | one source version wins; loser retries or conflicts |
| history UPDATE or DELETE | rejected by PostgreSQL |
| migration/backfill restart | converges without duplicate events |
| stale or changed receipt replay | denied |
| cross-Tenant root, member, or receipt | denied before identity disclosure |
| historical resolver failure | zero Project, proposal, Voucher, P&L, or administration mutation |

## 17. Stage-A Exit Gate

Stage A is complete only when:

1. every admitted organization, membership, and leadership writer is inventoried;
2. all three histories are immutable, typed, versioned, and queryable;
3. every live mutation appends history in the current-projection transaction;
4. backfill is replay-safe and exposes honest completeness limits;
5. point-in-time organization ancestry, descendants, roster, and leadership
   resolve deterministically;
6. current OA authority and current EOS leadership are revalidated separately
   from historical observation;
7. former authority, stale receipt, cross-Tenant, partial history, and
   unproven lineage fail closed;
8. actual EOS/OA PostgreSQL migration, restart, replay, concurrency, and
   immutability tests pass;
9. existing service regression and coverage floors remain intact; and
10. no NSL, IA profile, Web route, public product query, process, worker, or
    queue is activated.

## 18. W80-CA00Y-B Handoff

After Stage A closes, `W80-CA00Y-B` may define and activate:

- organization-scoped versions of `PROJECT.PROJECT.LIST/GET`;
- organization-scoped `BUSINESS.PROPOSAL.LIST/GET`;
- a canonical Voucher lifecycle `FINANCE.VOUCHER.LIST/GET`;
- separately authorized organization-scoped
  `FINANCE.PROJECT_PNL.LIST/GET`;
- current-roster versus historical-roster natural-language semantics;
- specific-member resolution with ambiguity clarification;
- EOS set-based owner handlers, AE facades, NSL READ Skills, signed artifacts,
  capability locks, IA profiles, and user-facing projections; and
- PostgreSQL, live provider, Playwright, restart/replay, privacy, and Full Gate
  acceptance.

Stage B must consume the Stage-A receipt. It cannot accept a model-selected
subject UUID, expand a roster in the browser, issue one N+1 self query per
employee, use WC as a READ queue, or add a second organization SoR.

## 19. Final Decision

The approved progression is:

```text
current organization projection
  -> immutable organization/membership/leadership history
  -> honest backfill completeness
  -> deterministic as-of graph and roster
  -> fresh current OA and leadership authorization
  -> query-bound historical observation receipt
  -> protected Stage-A Gate
  -> organization-scoped owner handlers and NSL activation in W80-CA00Y-B
```

This order preserves current administration and approval behavior while making
historical organization reads deterministic, auditable, revocable, and safe
for later natural-language expansion.
