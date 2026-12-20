# NeX MyBee W80-CA00Y-B Organization-Scoped Project, Proposal, Voucher, and P&L NSL Activation v1.0

## 1. Status And Authority

- Decision date: `2026-12-20`
- Status: `IMPLEMENTED_VERIFIED_STAGE_B_CLOSED`
- Repository: `nurigitdev/2607_nex_platform`
- Reviewed branch: `codex/mybee-w80-diagnostic-logging`
- Required predecessor: `W80-CA00Y-A` is `IMPLEMENTED_VERIFIED_STAGE_A_CLOSED`
- Reused temporal baseline: `W80-CA00W-A`, `W80-CA00W-B`, and
  `W80-CA00W-B.9A`
- Reused canonical-operation baseline: `W80-CA00V`
- New process, worker, queue, or organization source of truth: prohibited
- NSL compiler/runtime change: prohibited
- WRITE activation: prohibited
- Remote provider: required only for final IA natural-language acceptance

This controlled amendment activates organization-scoped READ behavior after
Stage A established immutable organization, membership, and leadership history.
It does not replace the current self-scoped Project/P&L reads or the existing
owner-only proposal and Voucher APIs. It extends them through versioned,
server-authorized selectors and converges menu/API and Agent requests on the
same EOS owner-service handlers.

## 2. Product Goal

The platform must answer current and historical natural-language questions such
as:

- Which Projects include members of the team I currently lead?
- Which Projects involved people who belonged to my team during 2024?
- Which Projects include a specific member of my group?
- Which proposals did members of my team submit during a selected period?
- Which Vouchers did a specific member of my group submit while that person
  belonged to the group?
- Show Project P&L summaries for Projects involving the members in my admitted
  organization scope.

The answer must derive Tenant, current requester, current leadership, historical
organization roster, Project participation, authorship, and confidential-read
authority from authoritative services. A prompt, model, browser, NSL source, or
Web client may propose business text and filters, but it cannot assert a trusted
subject UUID, organization UUID, roster, receipt, Project UUID, or OA decision.

## 3. Source-Backed Entry Inventory

| Surface | Current source-backed state | Stage-B decision |
|---|---|---|
| organization history | EOS immutable unit, membership, and leadership history plus as-of resolver and query-bound observation receipt are implemented by Stage A | consume without copying the graph or reviving historical authority |
| Project LIST/GET | temporal version 2 owner handlers, AE adapters, D12 NSL source, capability registration, and IA intent are active | add organization-scope selectors to the same handlers; preserve `SELF` behavior |
| Project P&L LIST/GET | temporal handlers, privacy guard, D04 NSL source, capability registration, and IA result publication are active | admit organization-derived Project sets and reapply privacy per Project/period |
| proposal LIST/GET | EOS `BUSINESS.PROPOSAL.LIST/GET` exists but LIST is requester-owner only and no organization-scoped NSL READ is active | version the read contract and add set-based requester filtering after Stage-A authorization |
| Voucher pre-submission LIST/GET | EOS `FINANCE.VOUCHER_PRE_SUBMISSION.LIST/GET` exists and is preparer-owner only | retain as workflow-stage compatibility API |
| legacy Voucher draft LIST/GET | EOS `FINANCE.VOUCHER_DRAFT.LIST/GET` exists with Project access rules | retain as compatibility API; do not expose it as the Agent lifecycle vocabulary |
| Voucher candidate and Posting | candidate revision, review, approval, immutable Journal, and lineage exist across EOS tables and APIs | add read-only lifecycle aggregation under canonical `FINANCE.VOUCHER.LIST/GET` |
| OA Project/P&L actions | `project:project:read` and `project:pnl:read` exist | preserve and combine with Stage-A current organization authority |
| OA proposal/Voucher organization reads | proposal has owner checks but no admitted organization-read action; `finance:voucher-draft:read` is stage-specific | add canonical `business:proposal:read` and `finance:voucher:read`; old scopes never imply organization-wide access |
| WC | approval and coordination runtime | do not use as a READ queue or query fan-out mechanism |

Stage-B implementation must begin with an executable source audit. In
particular, Voucher accounting-submission time must come from an authoritative
immutable event or field. `updated_at` is not an acceptable substitute. If the
source audit proves that a required immutable event time or index is absent, a
focused EOS migration may be proposed before handler implementation. No
migration is admitted merely to duplicate an existing projection.

## 4. Canonical Operation Family

| Operation | Mode | Stage-B meaning |
|---|---|---|
| `PROJECT.PROJECT.LIST` | READ | bounded Projects whose admitted Project-membership intervals intersect the admitted organization roster intervals |
| `PROJECT.PROJECT.GET` | READ | one Project detail from the admitted organization-derived Project set |
| `BUSINESS.PROPOSAL.LIST` | READ | bounded proposals authored and submitted by admitted organization members under the selected temporal semantics |
| `BUSINESS.PROPOSAL.GET` | READ | one proposal summary/detail after organization, authorship, Project, and resource-detail authorization |
| `FINANCE.VOUCHER.LIST` | CONFIDENTIAL READ | bounded lifecycle summaries from pre-submission through candidate, approval, Posting, and Journal linkage |
| `FINANCE.VOUCHER.GET` | CONFIDENTIAL READ | one canonical Voucher lifecycle detail after fresh authority and evidence policy checks |
| `FINANCE.PROJECT_PNL.LIST` | CONFIDENTIAL READ | bounded, privacy-protected P&L summaries for the admitted organization-derived Project set |
| `FINANCE.PROJECT_PNL.GET` | CONFIDENTIAL READ | one P&L detail from the admitted organization-derived Project set and accounting period |

Existing owner-only and workflow-stage operations remain valid compatibility
surfaces. `FINANCE.VOUCHER.LIST/GET` is not an alias for one draft table. It is
a read-only EOS lifecycle projection that resolves the current business number,
preparer, Project, latest candidate revision, approval state, Posting state, and
immutable Journal reference from existing authoritative records.

No Stage-B operation may create, revise, submit, approve, post, reconcile, or
refresh durable business state. `FINANCE.PROJECT_PNL.RECONCILE` remains a
separate explicit governed WRITE.

## 5. Organization Scope Selector

### 5.1 Public business selector

The public selector may contain only business-facing candidate values:

```text
scope_mode              = SELF | LED_ORGANIZATION
organization_hint       = optional organization code or name candidate
member_hint             = optional employee number or display-name candidate
roster_time_mode         = CURRENT | AS_OF | DURING
as_of                    = required for AS_OF
period_start/period_end  = required for DURING
resource_states          = bounded operation-specific vocabulary
project_code             = GET or optional list filter
accounting_period        = P&L only
page_size/cursor         = bounded and opaque
```

The default is `SELF`. `LED_ORGANIZATION` is admitted only when current OA
authority and current EOS leadership prove that the requester currently leads
the server-resolved organization.

### 5.2 Server-derived identities

- `organization_hint` is resolved against organizations the requester currently
  leads. It never becomes an authority identifier by itself.
- If the requester leads exactly one matching organization, EOS chooses it.
- If zero organizations match, the request is denied.
- If multiple organizations match, IA returns a clarification request using
  safe organization code/name choices.
- `member_hint` is resolved by the trusted OA identity directory and then proven
  against the Stage-A roster. The model cannot supply the trusted subject UUID.
- Ambiguous names return a clarification result. The platform must not choose a
  person by list order or fuzzy-score tie breaking.

### 5.3 Point and interval observation evidence

`CURRENT` and `AS_OF` consume the Stage-A point-in-time observation resolver and
receipt directly. `DURING` cannot be implemented by choosing one point or by
repeating daily snapshots. Stage B must add an EOS interval resolver over the
same immutable Stage-A history tables. It returns membership intervals clipped
to the requested period and preserves history-origin and completeness markers.

The Stage-B interval receipt is query-bound evidence, not a new authority or a
second history model. It must carry the fresh current OA/leadership decision
hash, normalized period, root organization, ordered interval evidence digest,
history completeness, expiry, and selector digest. Partial pre-foundation
intervals fail closed rather than treating missing history as non-membership.

### 5.4 Bounded roster materialization

Stage A returns at most 100 roster rows per page. Stage B may collect multiple
pages inside EOS, but must:

1. use the same point or interval observation selector and root organization;
2. require one stable current-authority revision/hash across every page;
3. detect authority, leadership, history, or cursor drift and restart or fail;
4. produce an aggregate roster digest over ordered page evidence hashes;
5. enforce a versioned total-subject bound; and
6. return `ORGANIZATION_SCOPE_TOO_BROAD` with a request for a narrower
   organization, period, or member selector instead of silently truncating.

The client, Agent, and NSL runtime receive only the aggregate receipt reference
and safe result projection, not a trusted roster input.

## 6. Temporal Join Semantics

Organization membership and business-resource time must be joined explicitly.
Collecting everyone who belonged to an organization at any point and then
returning all of their records is prohibited.

### 6.1 `CURRENT`

- Resolve the roster at current server time.
- Project LIST uses current Project membership unless a separate Project period
  is supplied.
- Proposal/Voucher LIST filters resources authored by the current roster within
  the requested resource period.
- Current leadership and OA authority are still freshly evaluated.

### 6.2 `AS_OF`

- Resolve the organization roster at one observation instant.
- Project membership must contain the same instant.
- Proposal/Voucher submission time must equal or precede the instant only when
  the operation explicitly requests an as-of lifecycle snapshot; ordinary
  authored-record search uses `DURING`.
- P&L period authorization follows the existing full-period or admitted
  inception-partial rules from `W80-CA00W-B.9A`.

### 6.3 `DURING`

- Project results require an overlap among the requested period, organization
  membership interval, and Project membership interval for the same subject.
- Proposal results require `submitted_at` to fall inside both the requested
  period and the subject's organization membership interval.
- Voucher results require the authoritative accounting-submission event time to
  fall inside both the requested period and the subject's organization
  membership interval.
- Drafts never submitted during the period are not represented as submitted
  records.
- Results are de-duplicated by canonical resource identity after authorization,
  never before temporal evidence is evaluated.

All intervals retain the Stage-A half-open rule `[effective_from,
effective_until)`. Date-only user text is normalized by the server using the
Tenant timezone and is hash-bound in normalized UTC form.

## 7. Dual-Time Authorization And OA Actions

Every `LED_ORGANIZATION` query combines:

1. current OA subject, Tenant, account/session, and operation scope;
2. current EOS leadership for the selected root organization;
3. Stage-A historical organization observation evidence;
4. operation-specific resource authorization;
5. resource-specific privacy/detail policy; and
6. a query/result hash that binds all selectors and evidence references.

Required canonical actions are:

| Operation family | Current operation action |
|---|---|
| Project LIST/GET | `project:project:read` |
| proposal LIST/GET | `business:proposal:read` |
| Voucher LIST/GET | `finance:voucher:read` |
| Project P&L LIST/GET | `project:pnl:read` |

The requester must also possess `tenant:organization:read` for organization
observation. A Project role or old `finance:voucher-draft:read` grant does not
implicitly grant organization-scoped proposal or Voucher access.

Organization-scoped discovery does not mint Project membership or OA Project
entitlements for the leader. EOS admits each Project only when immutable
organization membership and Project membership evidence intersect under the
selected temporal rule. Project detail and P&L then apply their own current
operation action and privacy policy. The derived Project set is a query result,
not a durable authorization grant.

An old receipt is not a bearer grant. Scope revocation, leadership change,
account suspension, Tenant mismatch, receipt expiry, history drift, or query
digest mismatch denies the request. Former leaders cannot use their historical
leadership to inspect the organization they once led.

## 8. List, Detail, Attachment, And Privacy Boundary

### 8.1 List projections

LIST results are bounded summaries. They may include user-facing identity,
business number, title/description summary, Project Code, state, requester or
preparer display name, business date, currency, and approved total when the
operation policy admits it.

LIST results must not include:

- raw attachment/object references;
- receipt tokens, OA decisions, internal UUIDs, or roster members not present in
  the result;
- raw prompt, plan, approval evidence payload, account lines, payroll detail,
  provider data, or infrastructure metadata.

### 8.2 Detail projections

GET is authorized independently from LIST. Discovering an item in a list does
not automatically authorize:

- proposal attachment download;
- Voucher evidence download;
- account line detail;
- approval comments containing personal information;
- P&L payroll or difference-sensitive fields.

Existing RustFS/object evidence access policy and short-lived owner-safe access
grants remain authoritative. Stage B returns attachment metadata only when the
detail policy admits it and never embeds object credentials.

### 8.3 P&L privacy

The existing payroll privacy, difference-attack guard, minimum cohort policy,
period containment, watermark, and stale-projection behavior remain mandatory.
Organization scope changes candidate discovery only. It does not weaken the
per-Project/per-period privacy decision.

## 9. Set-Based Owner Handler Contract

EOS remains the owner of organization history and MyBee business records. The
Stage-B handler pipeline is:

```text
trusted caller context
  -> normalize public business selector
  -> fresh OA action decision
  -> current EOS leadership resolution
  -> Stage-A point receipt or Stage-B interval receipt page set
  -> aggregate roster digest
  -> one set-based resource query
  -> temporal interval join
  -> operation-specific detail/privacy policy
  -> stable pagination and safe projection
  -> query/result receipt
```

The implementation must not issue one self-query per roster member. SQL uses a
bounded subject set or relational join and stable ordering. Public pagination
uses an opaque cursor bound to the operation, normalized selector, aggregate
roster digest, authority revision, and last complete sort key.

## 10. Owner And Runtime Responsibilities

| Owner | Responsibility |
|---|---|
| OA | current identity, session, Tenant, canonical operation actions, trusted member-candidate resolution, revocation |
| EOS organization | current leadership, historical roster pages, aggregate observation evidence |
| EOS business handlers | Project, proposal, Voucher lifecycle, and P&L set-based queries, temporal joins, privacy, stable cursor |
| AE API | strict service consumers, AgentContext binding, clarification, NSL adapters, owner-scoped result publication |
| IA | classify intent and business-facing selectors; never manufacture trusted IDs or receipts |
| NSL | execute one typed deterministic READ operation; no DB, roster expansion, authority, or fan-out logic |
| WC | no role in normal READ execution |
| AE Web | display clarification and safe result projections; never build the trusted organization scope |

Product Operation remains a contract and owner-service handler, not a new
deployment unit. Existing AE Runtime workers, EOS API, and installed capability
registry are reused. A new process, worker, JobQueue, or WC route requires a
separate independently proven asynchronous lifecycle and is out of scope.

## 11. NSL And Installed Activation

Stage B must version and admit eight READ capabilities:

```text
PROJECT.PROJECT.LIST
PROJECT.PROJECT.GET
BUSINESS.PROPOSAL.LIST
BUSINESS.PROPOSAL.GET
FINANCE.VOUCHER.LIST
FINANCE.VOUCHER.GET
FINANCE.PROJECT_PNL.LIST
FINANCE.PROJECT_PNL.GET
```

- D12 owns Project and proposal READ Skills.
- D04 owns Voucher and P&L READ Skills.
- Existing Project/P&L semantic identities remain immutable. Organization scope
  is introduced by a new version only when the input/result schema changes.
- Proposal sources must be admitted from repository source, schema, compiler
  output, semantic hash, and signed bundle evidence.
- Voucher lifecycle sources are new canonical READ artifacts and must not reuse
  a remembered hash from a stage-specific operation.
- Registry, bundle lock, activation lock, rollback lock, OCI package, Compose
  readiness, and adapter versions advance as one release set.
- NSL receives a trusted internal receipt reference from the adapter. The public
  Skill input contains only normalized business selectors.

## 12. IA Intent And Clarification

Representative intent mapping:

| User text | Operation | Selector |
|---|---|---|
| “우리 팀원이 참여 중인 프로젝트” | `PROJECT.PROJECT.LIST` | `LED_ORGANIZATION`, `CURRENT` |
| “2024년 당시 우리 팀원이 참여했던 프로젝트” | `PROJECT.PROJECT.LIST` | `LED_ORGANIZATION`, `DURING 2024` |
| “우리 그룹 홍길동이 참여한 프로젝트” | `PROJECT.PROJECT.LIST` | `LED_ORGANIZATION`, member candidate |
| “우리 팀원이 이번 달 상신한 품의서” | `BUSINESS.PROPOSAL.LIST` | `LED_ORGANIZATION`, current roster, resource period |
| “2024년 당시 팀원이 상신했던 전표” | `FINANCE.VOUCHER.LIST` | `LED_ORGANIZATION`, `DURING 2024` |
| “우리 그룹 프로젝트의 11월 손익” | `FINANCE.PROJECT_PNL.LIST` | `LED_ORGANIZATION`, accounting period |

If “our team/group” maps to more than one currently led organization, or a
member name is ambiguous, IA returns typed `CLARIFICATION_REQUIRED` output with
safe candidates. It does not run a broader query, choose the first match, or
fall back to Tenant-wide access.

`SELF` requests continue to use the existing temporal path and do not require
the organization-leader receipt. This preserves ordinary employee behavior and
avoids forcing every personal READ through the leadership contract.

## 13. Compatibility And Rollback

- Existing owner-only proposal/Voucher endpoints remain unchanged.
- Existing Project/P&L temporal capabilities remain active until the new
  release set passes protected acceptance.
- Stage-B versions must read existing EOS records without rewriting them.
- Rollback restores the previous capability/activation locks and disables
  organization-scoped intent selection while leaving Stage-A history intact.
- Stage-A migrations `2579` and `2580` are not rolled back.
- Cached or persisted result projections created under a revoked authority
  revision are not reused for a new request.

## 14. Explicit Non-Goals

Stage B does not:

- add organization administration or history mutation;
- infer organization identity across split/merge/replacement lineage;
- allow former leaders to inspect historical rosters;
- add proposal, Voucher, Journal, allocation, or P&L WRITE behavior;
- refresh P&L implicitly;
- expose evidence binaries or object credentials in LIST results;
- create a second organization, Project, proposal, Voucher, or P&L source of
  truth;
- use WC as a query queue;
- add a process, worker, JobQueue, database polling loop, or NSL runtime change;
- use a model-selected UUID, roster, OA role, or receipt; or
- hardcode Tenant, organization, member, Project, amount, period, or live
  scenario values in product code.

## 15. Acceptance Matrix

| Scenario | Required result |
|---|---|
| self query | existing self-scoped behavior and operation identity preserved |
| current team/group | current leader and current roster produce bounded set-based results |
| historical as-of | roster and resource intervals resolve at the same admitted instant |
| historical during | only resource events occurring while the author/member belonged to the organization are returned |
| specific member | trusted server resolution plus roster proof; ambiguity requests clarification |
| Project overlap | organization membership and Project membership intervals intersect |
| proposal authorship | `submitted_at` is inside the organization interval |
| Voucher authorship | authoritative accounting-submission time is inside the organization interval |
| Voucher lifecycle | draft/candidate/approval/Posting/Journal lineage is one read-only projection without duplicate rows |
| P&L | Project/period authorization and privacy guard pass per result |
| list vs detail | list discovery does not grant attachment, evidence, account-line, or payroll detail |
| pagination | opaque stable cursor, no duplicate/omitted item, selector and receipt binding |
| large roster | bounded typed denial; no silent truncation or N+1 fan-out |
| former leader | denied despite historical leadership |
| authority change | old aggregate receipt and result cache rejected |
| incomplete history | fail closed with completeness reason |
| split/merge lineage | `HISTORICAL_ORG_LINEAGE_UNPROVEN` |
| cross-Tenant | denied before business result materialization |
| replay/restart | same admitted selector/evidence returns the same semantic result hash |
| menu vs IA | same owner handler and equivalent post-policy result hash |
| zero mutation | no organization or business row changes during READ acceptance |

## 16. Implementation Slices

### W80-CA00Y-B.1: Source, Operation, And Submission-Time Reconciliation

- audit current Project/P&L, proposal, Voucher, Journal, OA action, AE facade,
  NSL source, registry, and installed activation state;
- freeze the exact authoritative proposal and Voucher submission timestamps;
- decide whether a focused EOS migration/index is genuinely required;
- freeze operation versions, compatibility surfaces, and fixture-residue rules.

### W80-CA00Y-B.2: Organization Scope Selector, Interval Resolver, And Aggregate Receipt

- implement current-led organization and specific-member candidate resolution;
- add deterministic interval roster reduction over the Stage-A immutable
  histories for `DURING` without snapshot polling;
- aggregate point or interval roster pages with one stable authority revision;
- bind typed selectors, roster digest, clarification, and total-subject limits;
- verify former leader, ambiguity, expiry, revocation, and cross-Tenant denial.

### W80-CA00Y-B.3: Organization-Scoped Project LIST/GET

- extend the existing temporal Project owner handlers with organization scope;
- implement Project/organization membership interval intersection;
- preserve self scope, Project Code detail, stable cursor, and versioned result
  identity;
- verify actual EOS/OA PostgreSQL.

### W80-CA00Y-B.4: Organization-Scoped Proposal LIST/GET

- add `business:proposal:read` authority;
- implement set-based requester and `submitted_at` temporal filtering;
- add safe list and separately authorized detail projections;
- preserve existing owner-only proposal APIs and approval behavior.

### W80-CA00Y-B.5: Canonical Voucher Lifecycle LIST/GET

- freeze `FINANCE.VOUCHER.LIST/GET` schema and lifecycle identity;
- add `finance:voucher:read` authority;
- join pre-submission, candidate revision, approval, Posting, and Journal
  lineage without mutation or duplicate business rows;
- enforce preparer/submission interval, detail/evidence policy, and pagination.

### W80-CA00Y-B.6: Organization-Scoped Project P&L LIST/GET

- derive and de-duplicate the authorized Project set from organization and
  Project membership interval evidence;
- reuse existing period resolver, inception partial-period rule, privacy,
  difference-attack, freshness, and watermark contracts;
- verify per-item denial and no partial confidentiality leak.

### W80-CA00Y-B.7: NSL Source, Schema, Bundle, And Capability Admission

- version existing Project/P&L sources only where schemas change;
- add proposal and Voucher READ Skills and tool bindings;
- compile, hash, sign, package, register, activate, and prepare rollback locks;
- verify OCI/Compose source and lock parity with no fixture/demo dependency.

### W80-CA00Y-B.8: AE Facade, IA Intent, Clarification, And Result Projection

- add strict EOS/OA consumers and trusted AgentContext bindings;
- add role/scope/time/member-aware intent profiles and clarification outputs;
- publish owner-scoped user-facing Project, proposal, Voucher, and P&L results;
- keep browser inputs business-facing and internal IDs hidden.

As-Built status: `IMPLEMENTED_VERIFIED`. Active intent profile v2 and prompt
v21 cover all eight signed READ operations. Project/P&L and Proposal/Voucher
facades derive authority from the authenticated session, reject internal
authority inputs, and publish user-safe Workspace projections. The final AE
Slice Gate passed with `8125 passed`, statement coverage `96.21%`, and branch
coverage `94.07%`. See
`docs/slices/mybee_phase1_w80_ca00yb8_ae_facade_intent_result_projection.md`.

### W80-CA00Y-B.9: PostgreSQL Checkpoint And Installed Readiness

- run actual EOS/OA/AE PostgreSQL current/historical/revocation/restart matrix;
- verify set-based query plans, bounded latency, cursor behavior, and zero
  mutation;
- verify installed registry/lock/readiness and rollback composition.

As-Built status: `IMPLEMENTED_VERIFIED`. The protected runner applies the
repository-discovered migration heads to isolated schemas on the actual
EOS/OA/AE test databases, verifies admitted indexes and query plans, and
executes the current/historical authority, revocation, restart, replay,
cross-Tenant, privacy, and installed-readiness matrix. The matrix passed with
`135 passed`; business-table counts were unchanged and all temporary schemas
were removed. See
`docs/slices/mybee_phase1_w80_ca00yb9_postgres_checkpoint_installed_readiness.md`.

### W80-CA00Y-B.10: Protected Live Acceptance And Closure

- run current team, historical team, specific-member, proposal, Voucher, and
  P&L IA journeys with the live generation provider;
- save numbered Playwright evidence and restricted DEBUG receipts;
- verify menu/API/IA convergence, privacy, replay, restart, cross-Tenant,
  fixture residue, and zero residue;
- run Repository Full Gate and freeze the Stage-B As-Built baseline.

As-Built status: `IMPLEMENTED_VERIFIED_STAGE_B_CLOSED`. The exact-head r13
installed journey passed all eight canonical READ operations against actual
PostgreSQL, Compose, OpenBao, RustFS, Playwright, and the live
`Qwen3.8-Flash-Next` generation provider. Menu/API/IA owner hashes converged,
restart replay reproduced the stable result, cross-Tenant injection was denied,
and all queues and temporary resources returned to zero residue. Eleven
numbered screenshots are retained under
`reports/mybee/w80-ca00yb10-organization-read/`. The exact-head Repository Full
Gate passed `27,071` tests with statement coverage `96.0183%` and branch
coverage `94.2993%`. See
`docs/slices/mybee_phase1_w80_ca00yb10_protected_live_acceptance_closure.md`.

## 17. Checkpoint And Provider Plan

Recommended gates:

1. after `.2`: authority/selector focused checkpoint;
2. after `.6`: EOS/OA PostgreSQL owner-handler checkpoint;
3. after `.8`: AE/NSL installed capability checkpoint;
4. `.9`: actual PostgreSQL protected gate; and
5. `.10`: live provider, Playwright, and Repository Full Gate.

Remote embedding and reranking providers are not required. The live generation
provider is required only for `.10` IA intent/clarification acceptance. All
administrative, authority, owner-handler, NSL adapter, replay, restart, and
privacy tests must remain executable without a remote model.

## 18. Entry And Exit Gates

### Entry

- Stage A status is `IMPLEMENTED_VERIFIED_STAGE_A_CLOSED`.
- migrations `2579` and `2580` are admitted on actual EOS PostgreSQL.
- current OA and EOS leadership decisions are available.
- existing W-B temporal Project/P&L operations remain active.

### Exit

Stage B closes only when:

1. all eight operation contracts use EOS owner-service handlers;
2. self behavior remains compatible;
3. organization scope is derived only from fresh current authority plus Stage-A
   evidence;
4. Project, proposal, Voucher, and P&L temporal joins match this contract;
5. proposal/Voucher list and detail privacy are separately enforced;
6. no N+1 self-query fan-out, WC READ queue, new process, or second SoR exists;
7. installed Skill sources, semantic hashes, signed bundles, registry, locks,
   Compose, OCI, and readiness are one complete release set;
8. actual PostgreSQL, restart, replay, revocation, cross-Tenant, privacy, live
   provider, Playwright, and Full Gate evidence pass; and
9. product code and images contain no Tenant/member/Project/scenario fixture or
   demo binding.

## 19. Final Decision

The approved progression is:

```text
fresh current OA action and EOS leadership
  -> Stage-A immutable organization observation receipt pages
  -> aggregate roster digest and trusted member resolution
  -> set-based EOS temporal owner handler
  -> operation-specific detail/privacy policy
  -> deterministic NSL READ
  -> AE owner-scoped result publication
```

`W80-CA00Y-B` is closed as an activation and convergence stage, not a new orchestration
platform. It extends proven temporal handlers and installed runtime components
so that current leaders can ask natural-language questions about current or
historical organization-scoped Projects, proposals, Vouchers, and P&L without
turning historical authority into current access or moving deterministic
business reads into the model.
