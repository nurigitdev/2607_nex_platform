# NeX MyBee W80-CA00M Platform and Tenant Administration, Audit, and Tenant-Safe Observability Boundary v1.0

**Status:** DESIGN FROZEN / PRE-IMPLEMENTATION

**Predecessor:** W80-CA00L

**Boundary:** OA platform authority and Tenant lifecycle -> initial Tenant
administrator delegation -> Tenant user and authorization administration ->
authentication audit -> AG control/observe separation -> MO/CX/service
Tenant-safe observability -> role-aware AE Web administration -> protected
cross-tenant acceptance

**Database migration:** Expected after storage-fit audit. Existing
`oa_tenants`, subjects, memberships, sessions, credentials, roles, groups,
authorization events, AG observability, MO telemetry, CX ownership/storage,
and AE session structures remain authoritative. Additive persistence is allowed
only where cross-Tenant platform authority, Tenant lifecycle revision/audit, or
durable Tenant usage facts cannot be represented without overloading a current
table. Exact table names and indexes are admitted by the implementation Slice;
no current table may be duplicated merely to simplify a UI query.

## 1. Purpose

NeX Platform already provides durable identity, Tenant membership, session,
role/group authorization, service trust, operational events, AG operations,
provider readiness, CX private storage, and a bounded AE Web operations page.
Those capabilities were developed as service foundations, but they do not yet
form one coherent administrative product.

The current `admin` and `operator` labels do not distinguish:

1. a human who may create, suspend, and maintain Tenants for the whole
   Platform;
2. a human who may administer users and permissions only inside one Tenant;
3. a human who may observe Tenant-safe service status but may not control the
   shared deployment; and
4. a Platform operator who may acknowledge alerts, change runtime state, or
   perform other AG-governed control actions.

This ambiguity is unsafe. Reusing one generic `admin` role would either grant a
Tenant administrator excessive shared-infrastructure control or prevent that
administrator from seeing operational information needed to support users.

This amendment establishes the administrative authority model, Tenant and user
lifecycle, authentication audit contract, control/observation split,
Tenant-safe service projections, and role-aware administration shell before
W80 feature work expands the same ambiguous boundary.

## 2. Primary Decisions

### 2.1 Two administrative domains

The platform defines two explicit administrative domains:

- `PLATFORM`: cross-Tenant control-plane authority;
- `TENANT`: authority bound to exactly one Tenant.

`PLATFORM_ADMIN` is not implemented by assigning the same Tenant-local `admin`
role in every Tenant. It is an OA-issued cross-Tenant authority with an
explicit platform administrative domain and bounded scopes.

`TENANT_ADMIN` is a Tenant-scoped OA authority. It cannot create another
Tenant, grant Platform authority, inspect another Tenant, or control the shared
deployment.

Role labels in the browser are presentation hints only. Every protected API
must make an OA-backed scope and administrative-domain decision at request
time.

### 2.2 Control and observation are different authorities

Shared deployment observation does not grant shared deployment control.

- Platform Admin may receive both admitted observation and control scopes.
- Tenant Admin receives only Tenant-bound observation scopes unless a separate
  Tenant role grants a narrower administrative function.
- Tenant Operator is an optional read-only role for Tenant operations and audit
  monitoring.
- ordinary users receive neither administrative observation nor control.

AG alert acknowledgement, suppression, daemon control, runtime mutation,
provider rollout, secret/key operations, and similar actions remain Platform
control operations. A Tenant administrator may observe a safe projection but
cannot invoke those mutations.

### 2.3 Administration is not automatic content access

Tenant administration does not imply unrestricted access to business content.
Raw prompts, document bytes, artifact contents, payroll detail, private
evidence, secrets, provider endpoints, and user-owned material remain protected
by their domain and privacy scopes.

Tenant Admin may manage identities, grants, quotas, and audit metadata. Reading
protected business content requires the same explicit business authorization
as any other user. Platform Admin does not gain implicit Tenant-content access
merely by holding Platform authority.

## 3. Source-Backed Current State

### 3.1 Reusable foundations

The repository already provides:

- `oa_tenants` with `ACTIVE`, `DISABLED`, and `DELETED` storage states;
- Tenant-bound OA subjects and memberships;
- local credentials, federated identities, browser sessions, expiration, and
  revocation;
- Tenant-bound roles, groups, group membership, group-role assignment, and
  immutable authorization events;
- login success/failure, session issuance/introspection/revocation, password,
  token, and service-auth security events;
- effective authorization and Project entitlement resolution;
- signed user and service trust between AE, OA, AG, CX, MO, WC, EOS, and WA;
- AG operations, readiness, SLO, alerts, notifications, audit, and operator
  action foundations;
- MO provider readiness, telemetry, capacity, rollout, and model catalog
  foundations;
- CX owner/Tenant authorization, private storage, document, ingestion,
  retrieval, generation, and worker operations foundations;
- an authentication-first AE Web shell and a role-restricted read-only
  operations screen.

These remain canonical and must be extended rather than replaced.

### 3.2 Confirmed gaps

The source audit confirms:

- Tenant creation is currently coupled to subject bootstrap `ensure` behavior;
  there is no complete create/list/get/update/suspend/reactivate lifecycle API;
- no atomic product contract creates a Tenant and delegates its first active
  Tenant Admin;
- there is no admitted cross-Tenant human Platform authority model;
- `admin` and `operator` are generic role strings in AG and AE Web;
- OA authorization mutation APIs are service-facing and are not yet projected
  through an owner-safe Tenant administration facade;
- login and session security events exist, but explicit logout, idle expiry,
  absolute expiry, and administrator-forced termination are not sufficiently
  distinguished for an operator-facing access history;
- user deactivation is supported by lower-level identity states, but there is
  no complete Tenant Admin account-management workflow that atomically blocks
  credentials, revokes sessions, and disables effective grants;
- the AE operations summary is bounded and safe but is not a live AG-backed
  Platform/Tenant administration projection;
- AG observability and control routes share the same broad admin admission;
- MO and CX operational facts are not consistently reduced to Tenant-safe
  usage and availability projections;
- no one protected acceptance proves Platform-wide visibility, Tenant-only
  visibility, cross-Tenant denial, anti-escalation, soft deletion, and private
  content exclusion together.

## 4. Administrative Actor Model

| Actor | Administrative domain | Scope boundary | May control shared deployment | May observe |
| --- | --- | --- | --- | --- |
| Platform Admin | `PLATFORM` | all admitted Tenants, explicit filter required | yes, with control scope | platform and bounded Tenant metadata |
| Platform Operator | `PLATFORM` | shared runtime only | admitted runbook actions only | platform operations |
| Tenant Admin | `TENANT` | exactly one Tenant | no | own Tenant and shared-service safe status |
| Tenant Operator | `TENANT` | exactly one Tenant | no | own Tenant read-only operations/audit |
| Ordinary User | none | own subject/business grants | no | own business surfaces only |

A subject may hold more than one authority, but each request resolves one
explicit administrative domain and one target scope. Possessing Tenant Admin
authority in Tenant A cannot satisfy any decision for Tenant B.

The default policy prohibits self-promotion. A principal cannot grant a scope
that is outside the principal's current delegable scope set.

## 5. Canonical Scope Families

The exact token serialization remains owned by OA, but the following semantic
scope families are frozen:

### 5.1 Platform scopes

- `platform:tenant:read`
- `platform:tenant:admin`
- `platform:identity:read`
- `platform:operations:observe`
- `platform:operations:control`
- `platform:audit:read`

### 5.2 Tenant scopes

- `tenant:identity:read`
- `tenant:identity:admin`
- `tenant:authorization:read`
- `tenant:authorization:admin`
- `tenant:audit:read`
- `tenant:operations:observe`

Service-to-service scopes remain separate from human administrative scopes. A
browser session never receives a reusable service credential. AE is the
same-origin facade and forwards a signed, bounded operator context to OA or AG.

Scope implication must be explicit and minimal. In particular,
`tenant:identity:admin` does not imply `tenant:authorization:admin`, and
`platform:operations:observe` does not imply
`platform:operations:control`.

## 6. OA Tenant Lifecycle and Initial Administration

### 6.1 Tenant lifecycle

The canonical lifecycle is:

```text
PROVISIONING -> ACTIVE <-> SUSPENDED -> RETIRED
```

Existing persisted status values may require a compatibility mapping, but the
product API must not expose ambiguous deletion semantics.

- `PROVISIONING`: Tenant identity is reserved; interactive login is blocked.
- `ACTIVE`: admitted identities may authenticate and use granted services.
- `SUSPENDED`: new login and new work are blocked; records and audit remain.
- `RETIRED`: terminal business state; records remain subject to retention and
  legal policy.

Physical deletion of a Tenant is outside this amendment. Reactivation from
`SUSPENDED` is allowed by Platform Admin. `RETIRED` is terminal unless a later
controlled policy explicitly permits recovery.

### 6.2 Atomic first-admin delegation

Platform Admin creates a Tenant by supplying a stable Tenant ID, display name,
policy/profile references, and the first Tenant Admin identity or an admitted
existing subject reference.

Tenant activation succeeds only when the following are committed as one
restart-safe operation:

1. Tenant identity and lifecycle revision;
2. first subject and active Tenant membership;
3. admitted Tenant Admin role/group baseline;
4. first-admin assignment;
5. credential bootstrap or federation invitation reference;
6. immutable administrative audit event.

A Tenant must never be left `ACTIVE` without at least one active Tenant Admin.
Replay returns the same Tenant and delegation. Semantic mismatch under the same
idempotency key fails closed.

### 6.3 Platform authority bootstrap

The first Platform Admin is provisioned through a bounded installation-time
bootstrap, not through a normal Tenant UI. Subsequent Platform Admin changes
require existing Platform authority, fresh authentication, audit evidence, and
anti-self-lockout checks.

## 7. Tenant User Account Lifecycle

Tenant Admin may add, inspect, change, suspend, and reactivate ordinary user
accounts only in the administrator's own Tenant.

The product lifecycle is:

```text
INVITED or PROVISIONING -> ACTIVE <-> SUSPENDED
```

The user-facing “delete account” operation means **deactivate/suspend**, not a
database `DELETE`.

Deactivation must atomically or deterministically reconcile:

- subject/membership status to inactive;
- local credential or federated-login admission to blocked;
- all active browser sessions to revoked;
- Tenant role/group assignments to ineffective status;
- Project and domain grants according to their source-of-truth revocation
  contracts;
- a typed audit event with actor, target, reason code, trace, and timestamp.

Identity, membership, credential history, authorization events, session audit,
and business lineage remain preserved. A later privacy-retention process may
anonymize or purge eligible private fields, but it must preserve the minimum
non-repudiation tombstone and is not an account-management delete.

Tenant Admin cannot disable the last active Tenant Admin without an admitted
replacement or Platform Admin recovery path.

## 8. Tenant Role, Group, and Permission Administration

Existing OA Tenant-scoped roles, groups, memberships, group roles, effective
authorization, and authorization events remain the source of truth.

The Tenant administration facade must provide:

- bounded user and membership list/search;
- role and group list/create/update/disable;
- group-member and group-role assignment;
- current effective authorization preview;
- Project-scope references as read-only authority projections where EOS is the
  business source;
- immutable change history and actor attribution.

The facade must enforce:

- target Tenant equals the authenticated Tenant authority;
- requested scopes are a subset of the caller's delegable scopes;
- reserved Platform scopes cannot be created or assigned by Tenant Admin;
- subject, group, and role must belong to the same Tenant;
- expected revision is mandatory for mutation;
- exact replay is idempotent and stale revision fails closed;
- no role label, UI visibility, or cached session projection grants authority.

## 9. Authentication and Session Audit Contract

The canonical access-history taxonomy includes at least:

- `LOGIN_SUCCEEDED`
- `LOGIN_FAILED`
- `FEDERATED_LOGIN_SUCCEEDED`
- `FEDERATED_LOGIN_FAILED`
- `LOGOUT_SUCCEEDED`
- `SESSION_ISSUED`
- `SESSION_EXPIRED_IDLE`
- `SESSION_EXPIRED_ABSOLUTE`
- `SESSION_REVOKED_USER_LOGOUT`
- `SESSION_REVOKED_ADMIN`
- `SESSION_REVOKED_CREDENTIAL_CHANGE`
- `TOKEN_VALIDATION_FAILED`
- `SERVICE_AUTH_FAILED`

One logical logout may produce both a user-facing logout event and a session
revocation fact, linked by request/trace and session digest. It must not expose
the raw session token.

Tenant Admin may query only the administrator's Tenant by time range, subject,
event type, and outcome. Platform Admin may query cross-Tenant summaries and
explicitly selected Tenant detail under `platform:audit:read`.

Audit projections may include bounded timestamp, outcome, authentication
method, reason code, session digest, and privacy-safe client/network
fingerprint. They must exclude passwords, tokens, raw authorization headers,
full request payloads, and unrestricted user-agent or IP data. Retention,
export, and legal hold require explicit policy and audit.

## 10. AG Control and Observation Separation

AG routes are classified into two non-overlapping classes.

### 10.1 Platform observation

Read-only Platform observations include service readiness, SLO state, alert
counts, worker/queue health, provider capability availability, storage service
availability, and deployment version posture. They require
`platform:operations:observe`.

### 10.2 Platform control

Mutations such as alert acknowledge/suppress, worker or daemon control,
retry/replay, recovery execution, provider rollout, policy activation, purge,
and evidence export require `platform:operations:control` plus any narrower
operation-specific scope.

### 10.3 Tenant observation

Tenant-safe observation is read-only and requires
`tenant:operations:observe`. It contains only facts attributable to the target
Tenant or coarse shared-service availability. Tenant operators cannot
acknowledge a Platform alert or alter shared runtime state.

The existing generic `admin` compatibility role may remain temporarily for
historical sessions, but it cannot authorize new control routes after cutover.
Its retirement is explicit and test-enforced.

## 11. Tenant-Safe MO, CX, and Service Projections

### 11.1 Shared service status

Tenant Admin may see whether an admitted capability is `AVAILABLE`,
`DEGRADED`, `UNAVAILABLE`, or `NOT_OBSERVED`, along with a bounded incident
message and last-observed time.

Tenant projections must not expose:

- physical host names, IP addresses, ports, or provider endpoints;
- GPU/node inventory, exact memory allocation, secrets, or credentials;
- database connection details, filesystem paths, or object-storage keys;
- another Tenant's usage, identifiers, alerts, queue items, or content;
- raw logs, prompts, document text, embeddings, model input/output, or private
  evidence.

### 11.2 MO projection

MO exposes capability-level availability and the Tenant's admitted route
status. Model/provider revision, GPU capacity, rollout controls, and raw
telemetry remain Platform-only unless an explicitly safe product label is
admitted.

### 11.3 CX projection

CX exposes Tenant-owned storage usage, quota, document/object counts,
ingestion/index state, failed job counts, and bounded freshness. It does not
expose owner-private payloads, object references, chunk text, embeddings, or
cross-Tenant totals.

### 11.4 Attribution rule

Every Tenant-specific signal must carry an authoritative Tenant reference from
the source service. Signals that cannot be attributed are classified
`PLATFORM_SHARED`; they may contribute only to the coarse shared-service
status. AG and AE must never infer Tenant ownership from a free-form label.

## 12. AE Web Administration Information Architecture

The authenticated two-level navigation adds one role-aware `Administration`
group. Visibility follows server-issued administrative capabilities, not a
hard-coded role label.

### 12.1 Platform Admin views

- Tenant Management
- Platform Operations
- Platform Alerts and Audit
- Shared Provider and Storage Status

### 12.2 Tenant Admin views

- User Accounts
- Roles and Groups
- Login and Session History
- Tenant Service Status and Usage

### 12.3 Tenant Operator views

- Tenant Service Status and Usage
- admitted read-only audit views

The existing `Operations/Diagnostics` page is migrated or composed into this
hierarchy; it must not remain a second, conflicting authority surface.

All browser requests use same-origin AE facades. The browser does not call OA,
AG, MO, or CX internal endpoints directly and does not receive a service token.
Direct URLs remain protected even when the menu item is hidden.

## 13. Canonical Ownership

| Fact or action | Owner | Rule |
| --- | --- | --- |
| Tenant identity and lifecycle | OA | Platform-admin mutation only |
| Platform administrative authority | OA | Cross-Tenant, explicitly scoped, audited |
| Tenant membership and account status | OA | Tenant-bound lifecycle authority |
| Tenant roles/groups/effective grants | OA | Tenant Admin may delegate only bounded scopes |
| Project membership and Project Code | EOS with OA entitlement projection | Not editable from generic user administration |
| Authentication/session audit | OA | Append-only security facts |
| Platform operations/control | AG | Platform scope and runbook controls |
| MO provider/runtime truth | MO | AG/AE consume bounded projections |
| CX storage/content truth | CX | Tenant usage projection excludes private content |
| Browser administration facade | AE API | Same-origin, fresh OA authority, no second SoR |
| Administration UI | AE Web | Presentation and commands only |

## 14. Transaction, Replay, and Recovery Rules

- Tenant creation and first-admin delegation are restart-safe and
  idempotency-bound.
- User deactivation cannot report success until credential admission and
  active-session revocation have reached a deterministic result.
- Cross-service entitlement or usage delivery uses existing outbox/inbox and
  replay contracts; no distributed transaction is introduced.
- A failed downstream projection does not roll back OA identity authority; it
  creates a retryable reconciliation state that remains fail-closed for
  access.
- Exact replay returns the prior authoritative result. Same identity with
  different semantics fails closed.
- Stale revision, cross-Tenant target, last-admin removal, privilege
  escalation, and missing source attribution are non-retryable denials.
- Restart and ACK loss must not duplicate Tenant, account, role assignment,
  auth event, alert action, or usage fact.

## 15. Privacy, Security, and Retention

- Platform Admin and Tenant Admin actions are always audited.
- Administrative list APIs are paginated, filtered, bounded, and `no-store`.
- Passwords, hashes, raw tokens, secrets, private content, and raw diagnostic
  payloads are never returned.
- Login failure views must not become an employee-ID enumeration oracle.
- Tenant Admin cannot export unrestricted authentication history without an
  admitted export purpose and retention policy.
- Account suspension preserves business and audit lineage; it does not orphan
  approvals, Journals, Project history, or Agent results.
- Shared metrics use aggregation thresholds where a small cohort could reveal
  an individual's behavior.
- Platform-wide views must avoid difference attacks that reveal another
  Tenant's private usage through subtraction.

## 16. Compatibility and Cutover

- Existing user sessions, Tenant roles/groups, Project grants, and service
  tokens remain readable.
- Existing `admin`/`operator` sessions may use a bounded compatibility adapter
  for read-only operations during cutover.
- New Platform control operations require explicit Platform scopes from the
  first activation.
- New Tenant administration operations require explicit Tenant scopes and an
  exact Tenant authority binding.
- The compatibility adapter cannot mint Platform authority, cross Tenant
  boundaries, or become a permanent alternate path.
- Existing UI routes remain valid until the role-aware administration group is
  accepted, after which obsolete navigation aliases receive a documented
  retirement date.

## 17. Planned Implementation Slices

### W80-CA00M.1: Source Inventory and Administrative Authority Contract

- freeze Platform/Tenant actor, scope, delegability, route, and data-origin
  matrices;
- audit current generic `admin`/`operator` consumers and compatibility risks;
- decide the minimal additive persistence shape before migration.

### W80-CA00M.2: OA Tenant Lifecycle and First Tenant Admin Delegation

- implement versioned Tenant lifecycle and atomic first-admin assignment;
- add Platform authority admission, anti-lockout, idempotency, and audit;
- protect bootstrap and prevent Tenant self-creation.

### W80-CA00M.3: Tenant User Soft Lifecycle and Access Audit

- implement add/change/suspend/reactivate without physical deletion;
- revoke credentials/sessions and disable effective grants deterministically;
- add explicit logout, expiry, and forced-revocation audit projections.

### W80-CA00M.4: Tenant Role/Group Administration Facade

- expose existing OA role/group/member/assignment authorities through a signed
  AE facade;
- enforce same-Tenant binding, anti-escalation, revisions, and immutable audit;
- provide effective-authorization preview without content access.

### W80-CA00M.5: AG Observation and Control Authority Separation

- classify AG routes and replace generic admin admission;
- enforce Platform observe/control and Tenant observe boundaries;
- preserve service automation through separate service scopes.

### W80-CA00M.6: MO/CX/Service Tenant-Safe Observability Projection

- add source-attributed Tenant usage and capability/readiness projections;
- expose CX quota/storage/index summaries and MO capability availability;
- prohibit infrastructure, private payload, and cross-Tenant leakage.

### W80-CA00M.7: AE Web Role-Aware Administration Experience

- add Platform and Tenant administration navigation and protected pages;
- provide Tenant, account, permission, access-history, and safe operations
  workflows;
- preserve authentication-first routing and direct-URL denial.

### W80-CA00M.8: Protected PostgreSQL, Playwright, and Repository Gate

- run actual OA/AG/AE/CX/MO PostgreSQL and protected integration smokes;
- prove Tenant lifecycle, first admin, soft account removal, session audit,
  anti-escalation, cross-Tenant denial, safe observation, and Platform-only
  control;
- capture Platform Admin and Tenant Admin Playwright evidence;
- run the admitted two-lane Checkpoint/Full Gate profile and publish As-Built
  closure.

### W80-CA00M.9: Installed Administration Live Journey and Restart Acceptance

- run the canonical installed Platform/Tenant administration journey against
  the service-owned PostgreSQL databases;
- prove actual login, authority changes, suspension, restart, replay,
  cross-Tenant denial, and Playwright evidence.

### W80-CA00M.9A: Administrative Session Authority Projection Closure

This corrective prerequisite is executed before resuming `.9`:

- canonicalize human authority as `namespace:action` or
  `domain:resource:action` while isolating dotted service-token aliases;
- make scope-omitted login resolve current membership, Role/Group, and active
  Platform grants in OA;
- add bounded ordinary, approver, operator, and Tenant Admin creation profiles;
- revoke active sessions after authority mutation or suspension;
- prove real Platform/Tenant Admin login before the installed journey resumes.

Remote generation, embedding, and reranking providers are not required for the
core administration boundary. Provider health may be represented by protected
mock or loopback observations until the final optional live readiness check.

## 18. Acceptance Matrix

| Requirement | Acceptance |
| --- | --- |
| Platform authority | Platform Admin can manage Tenants without Tenant-role replication |
| Tenant isolation | Tenant Admin can act only within the bound Tenant |
| First admin | ACTIVE Tenant cannot exist without one active Tenant Admin |
| Anti-escalation | Tenant Admin cannot grant Platform or non-delegable scopes |
| Account lifecycle | Add/change/suspend/reactivate works without physical DELETE |
| Session shutdown | Suspension blocks login and revokes active sessions |
| Access history | Login, logout, expiry, and forced revocation are distinguishable |
| Authorization audit | Role/group/member changes retain actor and revision lineage |
| Observe/control split | Tenant observation cannot invoke AG control mutations |
| Tenant-safe MO/CX | Own usage/status is visible without private or cross-Tenant data |
| UI authority | Menus and direct routes follow server-issued capabilities |
| Privacy | Admin role alone does not expose business content or raw diagnostics |
| Replay/restart | Retried commands do not duplicate authority or audit facts |
| Protected closure | Actual PostgreSQL, Playwright, cross-Tenant denial, zero residue, and Full Gate pass |

## 19. Non-Goals

This amendment does not:

- build a Kubernetes or multi-host control plane;
- grant Tenant Admin shared deployment control;
- make Platform Admin an unrestricted reader of Tenant business content;
- replace OA with AG as identity or authorization source of truth;
- move MO provider truth or CX content/storage truth into AG;
- physically delete user, Tenant, audit, approval, Journal, or Project rows;
- implement HR master data, employment termination, legal discovery, SIEM, or
  full billing/chargeback;
- expose raw logs, prompts, documents, embeddings, secrets, database details,
  provider endpoints, or object references in a Tenant dashboard;
- infer Tenant ownership from labels, hostnames, model names, or browser input;
- allow the UI to grant authority by hiding or showing a menu.

## 20. Stop Conditions

Implementation must stop and request a decision when:

- Platform authority can only be represented by duplicating Tenant-local
  `admin` assignments;
- Tenant activation could complete without an active first Tenant Admin;
- a Tenant Admin could assign a scope the caller does not own or delegate;
- account suspension would require physical deletion or break historical
  business lineage;
- session revocation cannot be made deterministic after account suspension;
- AG observation and control cannot be separated without a compatibility
  decision;
- MO or CX cannot attribute a purported Tenant usage fact authoritatively;
- a Tenant projection could reveal another Tenant, raw infrastructure, private
  content, or protected credentials;
- browser-supplied Tenant, role, or scope would become authoritative;
- migration naming, row-level ownership, retention, or anti-lockout policy is
  ambiguous;
- protected PostgreSQL, cross-Tenant, Playwright, or repository coverage falls
  below the exact-head baseline.

## 21. Closure Contract

W80-CA00M closes only when the repository proves that:

1. Platform and Tenant administrative authorities are distinct OA-backed
   domains with explicit scopes;
2. only Platform Admin can create, suspend, reactivate, or retire a Tenant;
3. Tenant activation atomically establishes its first Tenant Admin;
4. Tenant Admin can manage users, roles, groups, and bounded permissions only
   inside the bound Tenant;
5. account removal is soft, revokes access, preserves history, and performs no
   database DELETE;
6. login, logout, expiry, credential revocation, and administrator termination
   are queryable as distinct Tenant-scoped audit facts;
7. AG Platform control is inaccessible to Tenant administrators while safe
   service observation remains available;
8. MO, CX, and service projections expose only authoritative Tenant-safe
   status and usage;
9. Platform and Tenant administration screens are server-authorized,
   same-origin, privacy-safe, and direct-route protected;
10. cross-Tenant denial, anti-escalation, replay, restart, ACK loss, zero
    residue, actual PostgreSQL, authenticated Playwright, and Repository Full
    Gate all pass exact head.

Until these conditions are met, the existing generic `admin/operator`
operations view remains a compatibility surface and must not be presented as a
complete Platform or Tenant administration product.
