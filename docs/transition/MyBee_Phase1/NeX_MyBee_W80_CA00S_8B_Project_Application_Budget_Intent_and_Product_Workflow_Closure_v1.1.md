# NeX MyBee W80-CA00S.8B Project Application Budget Intent and Product Workflow Closure v1.1

**Status:** COMPLETE / AS-BUILT FROZEN

**Predecessor:** W80-CA00S.8B-CA01

**Amends:** W80-CA00S only for Project-application Budget intent,
post-approval BudgetRequest promotion, cross-service responsibility, and the
installed application/review experience. All immutable Budget, Journal,
Project, authorization, and accounting boundaries remain in force.

**Boundary:** Project application revision -> immutable ProjectBudgetIntent ->
one composite Project committee case with finance review and optional Expert
Agent advice -> atomic ACTIVE Project and detailed initial Budget authority, or
ROUGH ceiling with blocked spending -> later Budget amendment BUSINESS_FORMAL

## 1. Purpose

W80-CA00S implemented the annual Budget Book, approved Account Budget,
Project binding, request/revision workflow, commitment control, execution
projection, and Project Budget menu. The canonical design also requires the
Project application and approval experience to carry Account-level Budget
planning. The installed Project application contract does not yet carry that
information.

The current `FINANCE.BUDGET_REQUEST` contract correctly requires an exact
ACTIVE Project Code. A Project application has only an application identity and
request code until committee approval allocates the registration code and
creates the ACTIVE Project. Relaxing the ACTIVE Project guard would allow
unapproved applications to enter the approved Budget workflow and would weaken
Project, Company, COA, and spending-authority checks.

This amendment closes the gap by introducing `ProjectBudgetIntent` as immutable
planning evidence inside each Project application revision. The Project
committee makes one composite decision over the Project and its initial Budget.
A positive initial Budget requires an explicit finance stage in that same WC
case. Exact ACCOUNT_DETAILED authority activates atomically with the Project;
ROUGH approves only a ceiling and remains non-spendable until controlled detail
admission. Separate Budget `BUSINESS_FORMAL` cases are reserved for later
amendments, not duplicate approval of the initial Project Budget.

## 2. Source-Backed Entry State

| Boundary | Current source-backed state | W80-CA00S.8B decision |
| --- | --- | --- |
| Project application persistence | `eos_project_app_revision.payload_json` retains an immutable, hash-bound Project application revision, but its typed contract has no Budget intent | Extend the revision payload and semantic hash with one typed `ProjectBudgetIntent`; do not create a second Project application store |
| Project application Web | The installed editor captures Project identity, PM, dates, currency, overview, attachments, and members but no Budget fields | Add an Account Budget section to the same DRAFT/revision editor |
| Project approval | EOS/WC review the immutable Project application revision and allocate the Project Code only on final approval | Use one composite case; positive initial Budget requires an explicit finance stage, and final proof binds the exact Project and Budget intent |
| Budget request | `eos_budget_request_line` requires Project ID/Code and EOS rejects a non-ACTIVE Project | Preserve the guard; create BudgetRequest only after Project activation |
| Approved authority | `eos_budget` and `eos_project_budget_binding` are immutable approved authority | Preserve both tables and the W80-CA00S.8A DB immutability triggers |
| AE Product facade | Project application and Project Budget are separate facades | Compose them through one Project application product workflow without browser-owned Tenant, Company, Budget Book, Project UUID, or approval identity |
| IA activation | IA may use Product facades but no Project Budget intent draft contract is installed | Add a generic Project-application Budget intent candidate and explicit user-review stop |
| PA lifecycle | PA is created only after Project activation | PA may assist detailed Budget preparation and observe readiness only after activation; it cannot approve its own Project or Budget |
| Expert Agent | No installed initial-Budget advisory checkpoint is bound to Project approval | Permit policy-selected hash-bound advisory evidence while prohibiting Agent approval authority |

## 3. Canonical Domain Separation

### 3.1 ProjectBudgetIntent is planning evidence

`ProjectBudgetIntent` records what the requester proposes while a Project has
no registration code. It is not one of the following:

- an `eos_budget` approved revision;
- an `eos_project_budget_binding` allocation;
- a reservation, commitment, VoucherCandidate, or PostedJournal;
- a substitute for the composite Project committee proof or a later Budget
  amendment BUSINESS_FORMAL proof;
- authority for PA, IA, or a browser to spend money.

The intent is part of the Project application revision. Once submitted, it is
immutable with that revision. Any correction creates the next Project
application revision and the previous intent remains historical evidence.

### 3.2 BudgetRequest remains an ACTIVE-Project contract

The existing `FINANCE.BUDGET_REQUEST.CREATE` boundary continues to require:

- one exact ACTIVE Project Code;
- one active annual Budget Book revision;
- an effective Company binding;
- admitted Company COA Accounts;
- current Project and Budget authority; and
- fresh requester and approval authorization at the applicable boundaries.

No nullable Project ID/Code is introduced into `eos_budget_request_line`. No
pending Project application is inserted into the approved Budget, binding,
commitment, execution, or Journal stores.

### 3.3 Composite approval and atomic initial authority

The Project committee reviews purpose, scope, period, parties, evidence, and
initial Budget as one application. Every positive initial Budget adds an
explicit WC finance stage resolved to a human principal with fresh
`finance:budget:approve` authority. Amount-tiered business stages may follow or
precede it according to the admitted policy, but all stages belong to one
immutable approval case and one application revision hash.

An optional or policy-required Expert Agent may produce hash-bound analysis
before the finance stage. Its output is advisory evidence only. It cannot claim
a human stage, satisfy finance authority, or create Budget rows.

For ACCOUNT_DETAILED, final approval runs one EOS transaction that creates the
ACTIVE Project and exact initial Budget/binding authority. Failure rolls back
both. For ROUGH, final approval creates the ACTIVE Project and approved ceiling
evidence but no spendable Account authority. Later Budget amendments remain
separate BUSINESS_FORMAL cases.

## 4. ProjectBudgetIntent Contract

### 4.1 Common envelope

Every new Project application carries exactly one intent envelope:

```json
{
  "schema_version": "eos_project_budget_intent.v1",
  "mode": "ROUGH | ACCOUNT_DETAILED",
  "context_kind": "ANNUAL_MOTHER | CHILD_PROJECT",
  "requested_posting_policy": null,
  "fiscal_year": 2027,
  "effective_from": "2027-01-01",
  "effective_until": "2027-12-31",
  "rationale": "Project Budget planning basis",
  "rough": null,
  "account_lines": [],
  "intent_hash": "sha256:..."
}
```

`context_kind` is an authority-derived projection and is returned to clients;
the browser cannot choose it. `requested_posting_policy` is null for child
applications. An authorized annual Mother setup may request `CHILD_ONLY` or
`MOTHER_AND_CHILD`, and the composite approval binds that policy. Tenant,
Company, Mother Project, annual Budget Book, Project application ID, requester,
and future Project ID/Code are authority-owned context and are not accepted as
browser-authored fields in the envelope.

`effective_until` may be null when the Project has no fixed end date. The
effective period must be inside both the Project application period and the
resolved fiscal-year Budget Book period. Amounts use canonical decimal strings,
never binary floating point.

For `CHILD_PROJECT`, EOS requires one active annual Budget Book and resolves the
active Mother Project before application submission. For `ANNUAL_MOTHER`, no
active Budget Book can be required because the approved Mother Project is the
Book's future authority reference. EOS instead requires an authorized annual
setup context, validates that no conflicting active Book exists for the same
Company/fiscal year, and validates detailed Accounts directly against Company
COA. After Mother Project activation, the ordinary Budget Book creation and
Budget approval workflow uses the new Project Code.

### 4.2 ROUGH mode

ROUGH mode supports an early application whose exact Account distribution is
not yet known:

```json
{
  "mode": "ROUGH",
  "rough": {
    "currency": "KRW",
    "total_amount": "300000000.0000"
  },
  "account_lines": []
}
```

Rules:

- `rough` is required and `account_lines` must be empty;
- `total_amount` must be non-negative and uses the configured currency scale
  for presentation while retaining canonical four-decimal persistence;
- a zero amount explicitly means no initial spending authority;
- positive ROUGH approval requires the composite case's finance stage but never
  auto-creates Account-level authority;
- after Project activation, readiness is `BUDGET_DETAIL_REQUIRED` until an
  owner-authorized detailed revision is reviewed and submitted; and
- PA or IA may propose detail, but a user must explicitly review it and a fresh
  finance-authorized human must admit it through the same product facade.

### 4.3 ACCOUNT_DETAILED mode

ACCOUNT_DETAILED mode carries one or more Account lines:

```json
{
  "mode": "ACCOUNT_DETAILED",
  "rough": null,
  "account_lines": [
    {
      "line_no": 1,
      "account_code": "8110",
      "currency": "KRW",
      "amount": "120000000.0000",
      "partition_intent": null,
      "effective_from": "2027-01-01",
      "effective_until": "2027-12-31",
      "rationale": "External labor"
    }
  ]
}
```

Rules:

- `rough` must be null and at least one line is required;
- every amount must be positive;
- duplicate `(account_code, currency, effective period)` lines are rejected;
- each Account must be active in the authority-derived Company COA at submit;
- the UI displays Account code and name, but Account ID stays server-owned;
- totals are derived and displayed per currency; a conflicting typed total is
  not admitted;
- child applications require `partition_intent=null` and EOS derives
  `CHILD_PROJECT`;
- annual Mother applications use `UNALLOCATED_POOL` by default and may request
  `MOTHER_DIRECT` only when the approved posting-policy workflow admits it;
- a Mother `partition_intent` is business input but never authority: EOS
  validates it against the final Book policy before promotion; and
- a detailed intent is promotable only while the exact application revision,
  Budget Book revision, Account set, and Project authority remain valid.

Every positive detailed intent requires a finance-stage approval in the same
Project committee case. The final composite decision approves the exact lines;
no second initial Budget approval case is created.

### 4.4 Intent identity and hash binding

The canonical `intent_hash` is a domain-separated semantic hash over the
normalized intent excluding the hash field itself:

```text
domain = EOS-PROJECT-BUDGET-INTENT-V1
```

The Project application revision hash includes the complete intent and its
validated `intent_hash`. A Project approval case binds the exact application
revision hash. A changed mode, Account, amount, currency, effective period, or
rationale therefore requires a new Project application revision and a new
approval case.

### 4.5 Project application schema compatibility

The new typed application payload is
`eos_project_application_draft.v3`. It requires `budget_intent` and preserves
all v2 Project owner, PM, member, Company, NVT, period, currency, overview, and
attachment semantics.

- Historical submitted, approved, and rejected v1/v2 revisions remain readable
  and are never rewritten.
- Existing ACTIVE Projects are not assigned invented Budget intent.
- A v1/v2 DRAFT or rejected application must create a v3 revision before a new
  post-cutover submission.
- New applications created after cutover require v3.
- Legacy read projection exposes `budget_intent=null` and
  `budget_readiness=LEGACY_NOT_DECLARED`; it cannot auto-promote.
- Compatibility parsing is read-only and cannot bypass new submit validation.

## 5. Persistence and Lineage

### 5.1 Project application persistence

The typed intent is stored inside the existing immutable
`eos_project_app_revision.payload_json`. No new Project application table or
queue is introduced. The application aggregate continues to point only to its
current revision; historical revisions remain append-only.

### 5.2 Initial BudgetRequest materialization lineage

During final Project approval, EOS resolves the new Project ID/Code and creates
initial materialization identity deterministically from:

```text
tenant_id + application_id + application_revision + intent_hash
```

The promoted BudgetRequest records:

- source kind `PROJECT_APPLICATION_BUDGET_INTENT`;
- source application ID and request code;
- source application revision;
- source application request hash;
- source Budget intent hash; and
- the resolved Project Code and exact Budget Book revision.

An additive EOS migration may add source-lineage and authority-kind fields to the existing
BudgetRequest revision. It must not add a parallel Budget request table or
relax the non-null Project ID/Code columns on Budget request lines.

Exact finalization replay returns the same request/revision and approved
authority. Reusing the same materialization identity with different semantics
fails with a typed conflict.

### 5.3 Detailed promotion state

For an approved ACCOUNT_DETAILED intent, one EOS transaction:

1. revalidates the complete application revision, composite proof, every stage
   decision, finance authority, SoD, and optional advisory evidence;
2. allocates the Project Code and creates the ACTIVE Project, Company binding,
   membership, entitlement, and PA handoff lineage;
3. creates the deterministic `INITIAL` BudgetRequest and exact line set with
   authority kind `PROJECT_COMMITTEE_INITIAL`;
4. creates an active annual Budget Book when the application is
   `ANNUAL_MOTHER`, or locks the existing exact Book revision for a child;
5. atomically appends all approved Budget and binding revisions; and
6. records outbox and owner-safe result lineage.

The Project application submission and final composite decision authorize only
that exact detailed revision. They cannot authorize later semantic changes.
Neither Mother nor child flow accepts browser-supplied Book or Mother identity.

### 5.4 Rough preparation state

ROUGH intent does not produce a malformed or empty BudgetRequest. After Project
activation, the Project readiness projection exposes `BUDGET_DETAIL_REQUIRED`.
An authorized owner may create detailed Account allocation through the ordinary
AE facade. The lines must use the approved currency and period and sum exactly
to the approved ceiling. A human with fresh finance authority admits the detail
and EOS atomically creates initial Budget/binding authority while retaining the
original Project proof and a new detail-admission hash. Semantic expansion
enters the ordinary Budget amendment workflow instead.

### 5.5 Canonical readiness projection

Budget readiness is a projection over Project application, Project, Budget
request, approval, and binding authority. It is not an independently editable
state machine or a browser command.

| State | Meaning | Spend authority |
| --- | --- | --- |
| `LEGACY_NOT_DECLARED` | Historical v1/v2 Project has no declared intent | none inferred |
| `BUDGET_DETAIL_REQUIRED` | ROUGH intent or zero-detail plan requires explicit detailed review | none |
| `INITIAL_FINALIZATION_PENDING` | Composite Project decision is complete but its atomic EOS finalizer has not committed | none |
| `BUDGET_APPROVED` | Exact Budget and Project binding revisions are approved | according to approved availability |
| `BUDGET_AMENDMENT_PENDING` | A later amendment is in BUSINESS_FORMAL review | current approved authority only |
| `BUDGET_BLOCKED` | Stale Book, Account, Project, authorization, or dependency prevents safe progress | none |

`BUDGET_BLOCKED` includes one typed reason and operator-safe evidence reference.
It never falls back to ROUGH amount, an older Account mapping, or an arbitrary
Budget Book revision.

### 5.6 Canonical operation identities

Existing Project application operations remain unchanged:

```text
PROJECT.APPLICATION.CREATE
PROJECT.APPLICATION.REVISE
PROJECT.APPLICATION.SUBMIT
PROJECT.APPLICATION.REQUEST_APPROVAL
```

The deterministic detailed initial activation boundary is:

```text
FINANCE.PROJECT_INITIAL_BUDGET.ACTIVATE
FINANCE.PROJECT_INITIAL_BUDGET.DETAIL_ADMIT
```

Both are EOS-owned operations, not public browser commands. `ACTIVATE` executes
inside composite Project finalization for exact detailed intent.
`DETAIL_ADMIT` requires the original ROUGH proof, exact ceiling equality, and a
fresh finance-authorized human decision. Both reuse the ordinary
`FINANCE.BUDGET_REQUEST.*` persistence and introduce no Budget-specific queue or
hidden approval path.

## 6. Lifecycle, Rejection, and Recovery

### 6.1 Project application rejection and re-entry

- Project rejection remains terminal for the approval case and the submitted
  application revision.
- The requester may open a new DRAFT revision from the rejected application.
- Budget intent correction is part of that revision and receives a new hash.
- Old Project and Budget intent revisions remain immutable evidence.

### 6.2 Initial Budget and later amendment failure

- ACCOUNT_DETAILED finalization failure rolls back Project activation and every
  initial Budget mutation; retry resumes the same composite decision.
- ROUGH detail rejection leaves the ACTIVE Project in
  `BUDGET_DETAIL_REQUIRED` with no authority.
- A later Budget amendment rejection does not rewrite or deactivate the Project
  or its last approved Budget revision.
- Correctable and terminal amendment outcomes use the existing Budget request
  lifecycle and never reopen the Project committee proof.

### 6.3 Replay, restart, and ACK loss

- Project approval replay cannot allocate another Project Code.
- Promotion replay cannot create another BudgetRequest or duplicate lines.
- WC delivery replay cannot create a second approval case for the same exact
  promoted revision.
- EOS restart resumes from durable Project approval, outbox, Budget request,
  and approval binding state.
- ACK loss may repeat publication but cannot duplicate Project, PA, Budget,
  binding, entitlement, or result publication.
- Stale Budget Book, Account, Project, or authorization state fails closed and
  records a typed readiness reason rather than falling back to guessed data.

## 7. Cross-Service Responsibility

| Owner | Responsibility | Explicit prohibition |
| --- | --- | --- |
| IA | Interpret natural-language Project and Budget planning input, choose ROUGH or propose detailed lines, ask for clarification, and create a DRAFT through AE | No Account invention, automatic submit, approval, Budget activation, or direct EOS call |
| AE API/Web | Authenticate the owner, provide COA/Book projections, render and validate the Budget grid, forward typed input, and stop for explicit review | No Tenant/Company/Project UUID authority from the browser and no second Budget SoR |
| WC | Run one composite Project case with explicit finance stage for positive initial Budget, then separate later amendment cases | No Budget mutation, Project creation, Agent substitution, or proof reuse across later amendments |
| Expert Agent | Produce policy-selected, hash-bound Budget analysis and recommendation before human finance review | No human stage claim, approval authority, Budget mutation, or fail-open recommendation |
| PA | After Project activation, observe Budget readiness and assist ROUGH-to-detailed planning through Product APIs | No pre-activation PA, self-approval, direct authority creation, hidden fixture, or scenario-specific plan |
| EOS | Own Project application revisions, composite atomic finalization, Budget intent validation, approved Budget/binding authority, and replay/restart invariants | No LLM-dependent business authority and no weakening of ACTIVE Project or Company/COA validation |
| OA | Provide fresh user/service authorization, approver roles, revocation, and SoD inputs | No Project, Budget, or accounting data ownership |

## 8. IA and Product Activation Contract

IA uses the same Project application facade as the menu path. The activation
contract is generic across Tenant, Company, Project purpose, Account count,
currency, and amount.

- If only a total estimate is known, IA proposes ROUGH.
- If every Account mapping is supported by admitted Company COA evidence, IA
  may propose ACCOUNT_DETAILED.
- An ambiguous, missing, inactive, or conflicting Account causes a clarification
  response; IA cannot fabricate or silently substitute an Account code.
- The user sees the draft and must explicitly save and submit it.
- Upstream semantic evidence may be reused according to existing cross-Agent
  freshness and integrity rules, but current OA/EOS authority is always
  re-resolved.
- Product Capability Registry and operation selection must not contain a Tenant,
  Project count, fixed Account, amount, or Live Journey fixture.
- Expert Agent analysis may inform the finance reviewer but never changes the
  candidate or advances an approval stage by itself.

PA is not the creator of a Project that does not yet exist. It enters only after
the Project activation event and receives owner-safe Project and Budget
readiness, never raw approval authority.

## 9. Installed Web and Approval Projection

### 9.1 Project application editor

The existing Project application editor adds one `Project 예산 계획` section:

- segmented mode control: `개략 예산` and `계정과목별 예산`;
- authority-derived fiscal year, Company, Mother Project, and Budget Book
  status displayed read-only;
- authority-derived `Annual Mother` or `Child Project` context displayed
  read-only;
- ROUGH currency and total amount;
- ACCOUNT_DETAILED rows with Account code/name selector, currency, amount,
  start/end date, rationale, and a Mother-only partition selector where policy
  permits direct Mother posting;
- add/remove line controls and totals per currency;
- right-aligned localized Money input without losing canonical decimal values;
- inline validation for duplicate/inactive Accounts, invalid periods, and
  unsupported currencies; and
- no internal UUID, service token, approval proof, or authority hash.

### 9.2 Project approval review

Project committee reviewers see:

- Project request code, title, owner, PM, period, members, overview, and
  attachments;
- Budget mode and rough or Account-detailed values;
- Account code/name, currency, amount, effective period, rationale, and totals;
- a clear notice that detailed initial Budget becomes authority only when the
  complete composite case and atomic finalizer succeed, while ROUGH remains
  non-spendable until detail admission; and
- rejection reason input and immutable decision time/identity.

### 9.3 Post-approval status

The requester and Project menu display three separate statuses:

```text
Project approval | Budget preparation/approval | Spending authority
```

The UI must not collapse `ACTIVE Project`, `Budget detail required`, later
`Budget amendment pending`, and `spendable Budget available` into one state.

## 10. Authorization and Spend Blocking

- Project application create/revise/submit continues to use Project application
  scopes and owner checks.
- Every positive initial Budget adds a finance stage whose human principal has
  fresh `finance:budget:approve` authority and satisfies SoD against the
  requester.
- Composite finalization is an EOS service-side idempotent action on the exact
  approved application revision. The requester and every human stage remain
  auditable; the service principal is recorded only as executor.
- The composite Project proof authorizes only exact initial authority. It cannot
  satisfy later Budget amendment BUSINESS_FORMAL proof.
- ROUGH detail admission requires the original ceiling proof, exact semantic
  containment, fresh finance authority, and a new detail-admission hash.
- No Budget binding means no reservation, commitment, spend execution, Voucher
  submission, or Journal posting admission for that Project/Account key.
- ROUGH total is never consulted as spendable availability.
- Revocation before promotion or finalization fails closed.

## 11. Productization Constraints

The implementation must:

1. reuse the existing Project application revision, Budget request/revision,
   WC approval, EOS outbox, generalized event/wait, Product Capability Registry,
   and JobQueue boundaries;
2. add no scenario-specific queue, worker, or Project/Budget store;
3. contain no fixed Tenant, Company, Project, Account, currency, amount, Project
   count, approval user, or Live Journey branch;
4. keep browser authority limited to business input and authenticated session;
5. use canonical semantic hashing rather than local digest implementations;
6. keep Project Code as user-facing identity and UUIDs as internal references;
7. preserve current BudgetRequest ACTIVE Project validation and W80-CA00S.8A
   DB-level immutability;
8. preserve historical revisions and approval cases as append-only evidence;
9. expose the same contracts to menu, IA, and installed runtime composition;
   and
10. fail closed on missing Book, Account, Project, authorization, proof, finance
    stage, advisory evidence when required, or dependency readiness; and
11. create no second initial Budget approval case for an exact detailed Project
    application.

## 12. Acceptance Matrix

### 12.1 Contract and unit acceptance

- ROUGH and ACCOUNT_DETAILED exact-schema admission;
- no hybrid rough/detail payload;
- amount, currency, effective-period, duplicate-line, and COA validation;
- application revision and intent hash determinism;
- changed intent creates a new application revision and approval case;
- ambiguous IA Account mapping returns clarification;
- browser cannot submit Company, Budget Book, Project UUID, Account ID, or
  approval authority; and
- detailed total is derived per currency.

### 12.2 Actual PostgreSQL integration

Using isolated schemas on actual EOS, WC, OA, and AE test databases:

1. create a positive ROUGH Project application, verify its finance stage,
   reject, revise, resubmit, and approve;
2. verify ACTIVE Project plus `BUDGET_DETAIL_REQUIRED` and zero Budget authority;
3. admit ROUGH detail with a finance-authorized principal and exact ceiling;
4. create an ACCOUNT_DETAILED application and review exact Account lines;
5. complete one composite case with a distinct finance-stage principal;
6. verify one EOS transaction created Project, INITIAL request, Budget, and
   binding, with no second initial approval case;
7. inject finalizer failure and prove complete rollback and exact retry;
8. verify optional/required Expert Agent evidence never advances a human stage;
9. replay Project and Budget deliveries without duplicate rows;
10. restart EOS/WC/AE/PA processing and resume from durable state;
11. deny stale Book/Account, cross-Tenant, unauthorized, and SoD violations;
12. prove reservation and spend fail before composite or detail finalization;
13. approve and reject later Budget amendments through BUSINESS_FORMAL; and
14. remove all isolated-schema residue.

### 12.3 Playwright and Live Journey

Authenticated Playwright proves:

- ROUGH and Account-detailed Project application editing;
- Account code/name search and per-currency totals;
- explicit user review before submission;
- reviewer projection including attachments and Budget intent;
- Project rejection/re-entry;
- one Project case with visible finance stage and optional advisory analysis;
- atomic detailed Project and initial Budget activation without duplicate case;
- Project ACTIVE with ROUGH detail pending and spending blocked;
- approved Budget availability after ROUGH detail admission;
- IA draft convergence with the same menu contract; and
- numbered screenshots and private DEBUG evidence with secret/binary redaction.

Remote generation is required only for the IA Live Journey portion. Contract,
service, PostgreSQL, WC, approval, replay, restart, and Web component tests do
not require a remote provider.

## 13. Recommended Slice Order

| Slice | Scope | Gate |
| --- | --- | --- |
| `W80-CA00S.8B.1` | v3 ProjectBudgetIntent, ROUGH/detail semantics, hash, compatibility, and composite-proof contract | focused contract tests |
| `W80-CA00S.8B.2` | EOS Project revision admission, Mother/child context, COA validation, and approval projection | EOS Slice Gate |
| `W80-CA00S.8B.3` | WC composite policy, finance stage/role-pool SoD, and Expert Agent advisory evidence | actual WC/OA PostgreSQL Checkpoint |
| `W80-CA00S.8B.4A` | Reconcile atomic initial Budget binding with asynchronous PA/D12 readiness; admit committee-proof authority basis without weakening either gate | design and migration entry gate |
| `W80-CA00S.8B.4` | Atomic detailed Project plus initial Budget finalizer, BudgetRequest lineage, rollback, and replay | actual EOS/WC/OA PostgreSQL Checkpoint |
| `W80-CA00S.8B.5` | AE/Web editor, approval projection, ROUGH detail admission, readiness, and spend blocking | AE/Web focused gate |
| `W80-CA00S.8B.6` | IA draft/clarification, PA detail assistance, installed composition, restart, ACK loss, and cross-Tenant gate | protected PostgreSQL and remote IA gate |
| `W80-CA00S.8B.7` | Installed detailed/ROUGH/amendment Live Journeys, Playwright evidence, Full Gate, and As-Built closure | Repository Full Gate |

Implementation proceeds one Slice at a time. A migration, authority change, or
workflow decision outside this frozen boundary stops the sequence for review.

### W80-CA00S.8B.7 As-Built Closure

**Status:** COMPLETE

The installed detailed and ROUGH journeys were replayed through the completed
W80-CA00T approval, consent, and reference line model. Canonical Compose,
eight service-owned test PostgreSQL databases, authenticated Playwright,
restart/replay, owner-scoped projection, and zero-residue checks passed. The
Repository Full Gate passed at 96.01% statement and 94.50% branch coverage.

Closure evidence:
[`docs/slices/w80_ca00t_8_full_gate_as_built_and_ca00s8b7_resume.md`](../../slices/w80_ca00t_8_full_gate_as_built_and_ca00s8b7_resume.md).

## 14. Entry Decision

W80-CA00S.8B is approved for implementation under the following fixed
decisions:

1. Project application Budget input is `ProjectBudgetIntent`, not approved
   Budget authority.
2. ROUGH and ACCOUNT_DETAILED are explicit, mutually exclusive modes.
3. The intent is immutable and hash-bound to the Project application revision.
4. Existing BudgetRequest ACTIVE Project validation remains intact.
5. One composite Project case includes a mandatory finance stage for every
   positive initial Budget.
6. Detailed initial Project and Budget authority finalize atomically with no
   second Budget approval case.
7. ROUGH approves a ceiling only; exact, finance-admitted detail is mandatory
   before spending.
8. Expert Agent evidence is advisory and never replaces human authority.
9. Later Budget amendments remain separate BUSINESS_FORMAL cases.
10. Menu and IA use the same AE/EOS product contracts.
11. PA enters only after Project activation and cannot self-authorize.
12. Productized, provider-neutral, Tenant-neutral implementation is mandatory.
