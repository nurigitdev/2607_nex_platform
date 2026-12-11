# NeX MyBee W80-CA00S Annual Mother Project, Account Budget, and Budget Control Boundary v1.0

**Status:** APPROVED / IMPLEMENTATION IN PROGRESS

**Predecessor:** W80-CA00R

**Boundary:** annual LegalEntity budget book and Mother Project -> Project and
Account budget request/revision -> BUSINESS_FORMAL approval -> immutable Budget
and Project binding authority -> reservation/commitment -> PostedJournal-derived
execution projection -> increase/decrease/transfer -> protected acceptance

## 1. Purpose

MyBee already has an immutable approved Budget SoR and an approved
Project-to-Budget binding. It does not yet provide the installed-product workflow
needed to create an annual Company budget, assign Account-level authority to
Projects, reserve that authority before spending, or amend it through approval.

This amendment defines that missing boundary. It supports the following business
model without turning the accounting Journal into a planning ledger:

1. each LegalEntity opens one annual budget book and one annual Mother Project;
2. the Mother Project carries the approved Company budget authority by Account;
3. Business, Development, and common-cost Projects receive approved Account-level
   budget authority from that annual book;
4. an approved posting policy determines whether actuals must use child Projects
   or may also use the Mother Project directly;
5. proposals, spend execution, vouchers, and Posted Journals consume that
   authority through explicit control checkpoints;
6. an approved increase, decrease, or transfer appends a new immutable Budget
   revision instead of mutating accounting facts;
7. Project P&L separates Mother direct, child, and consolidated values but does
   not become a second budget or Journal SoR.

## 2. Source-Backed Current State

| Capability | Current source-backed state | W80-CA00S decision |
| --- | --- | --- |
| Project hierarchy | EOS Project persistence already admits `parent_project_id`, `nvt_project_id`, and bounded hierarchy depth | Reuse it for Mother/child relationships; do not create a parallel Project tree |
| Approved Budget SoR | `eos_budget` stores immutable approved revisions by Company, fiscal year, optional Account, currency, amount, proof, operation, and semantic hash | Preserve it as the approved monetary authority; Account-controlled rows require an Account at the product boundary |
| Project budget authority | `eos_project_budget_binding` binds an approved Budget revision to an eligible Project with an amount or percentage limit | Preserve it as the approved Project allocation authority and append binding revisions |
| Capacity guard | EOS rejects Project bindings that exceed the approved Budget amount or percentage | Retain this guard and extend it with concurrent reservation/commitment admission |
| Approval authority | Existing Budget commit uses final `BUSINESS_FORMAL` proof and fresh OA authorization | Reuse WC/OA authority, SoD, replay, and revocation boundaries |
| Product access | EOS currently exposes protected internal Budget and binding APIs | Add AE product facades and user-review workflows; do not expose internal UUIDs as user identity |
| P&L projection | `eos_project_pnl_projection` carries planned budget, actual, and variance derived from authoritative data | Keep it rebuildable and read-oriented; it cannot authorize spend |
| Execution projection | The frozen design names `eos_budget_execution_projection`, but no complete active implementation exists | Implement a rebuildable projection backed by immutable Budget, commitment, and PostedJournal lineage |
| Budget workflow | No annual book, draft/revision line workflow, increase request, or transfer workflow exists | Add a productized request/revision boundary |
| Pre-spend control | No authoritative reservation/commitment boundary currently protects concurrent spend | Add a durable commitment ledger and fail-closed availability checks |
| Mother posting policy | Existing Project and Budget contracts do not distinguish strict child posting from small-Company direct Mother posting | Add an immutable, effective-dated Budget Book policy with `CHILD_ONLY` and `MOTHER_AND_CHILD` modes |

## 3. Productization Decisions

### 3.1 Budget and accounting remain separate

- Budget is approved future spending authority.
- Commitment is a controlled claim against that authority.
- PostedJournal is immutable accounting fact after recognition.
- VoucherCandidate remains a pre-posting accounting document, not a Budget draft.
- Budget requests, commitments, and projections must never insert synthetic rows
  into `eos_journal_header` or `eos_journal_line`.
- No generic `Budget Journal` mirroring accounting debit/credit is introduced.

This separation prevents planning revisions from looking like financial facts and
prevents Journal correction rules from being reused for a different lifecycle.

### 3.2 Existing approved Budget structures are retained

`eos_budget` and `eos_project_budget_binding` remain the authoritative approved
state. W80-CA00S adds user-review and execution-control structures around them;
it does not replace them.

Approval finalization atomically appends:

1. the next immutable `eos_budget` revision;
2. the corresponding Project binding revision when Project authority changes;
3. the approval and outbox lineage needed by downstream consumers.

Exact replay returns the same revisions. A semantic conflict fails closed.

### 3.3 Annual Mother Project is an authority container

- One active annual budget book exists per `(tenant, company, fiscal_year)`.
- That book references one annual Mother Project for the LegalEntity.
- Annual setup creates a DRAFT Mother Project application through the existing
  Project application contract. It must pass the same committee approval and
  registration-code finalizer as every other Project before activation.
- A DRAFT application or approved Project shell alone grants no spending
  authority; approved Account budget lines are still required.
- `CHILD_ONLY` is the default posting policy. In this mode the Mother Project is
  non-postable and actual costs must use approved child Projects, including
  explicitly created common-cost Projects.
- `MOTHER_AND_CHILD` is an explicit opt-in policy for smaller Companies or
  simpler annual budgets. It allows the Mother Project to receive actuals only
  within its separately approved `MOTHER_DIRECT` allocation.
- No separate `MOTHER_ONLY` mode is needed. `MOTHER_AND_CHILD` with no child
  allocation provides the same operational behavior without another policy.
- A child Project may hold several Account budget lines. Project hierarchy and
  Account classification are orthogonal; the platform does not force one child
  Project per Account.
- A Company may adopt the operational convention of Account-specific common-cost
  children without embedding that convention in product code.
- After the Mother Project and annual envelope are approved, a child Project
  still uses the standard Project application, registration-code, and lifecycle
  finalizer. It does not repeat the annual budget committee review, but its
  creation and Account allocations require a separate `BUSINESS_FORMAL` proof.
- Child activation and its initial budget bindings finalize atomically. A child
  Project does not receive authority merely because it references the Mother.

The Budget Book stores the immutable posting policy, policy revision, approval
proof, and `effective_from`. The browser cannot choose or change it directly.
Changing the policy requires a new `BUSINESS_FORMAL` decision and a new effective
revision; it never rewrites historical Journals.

### 3.4 Budget authority is Account-scoped

The canonical control key is:

```text
tenant_id + company_id + fiscal_year + project_id + account_id + currency
```

An Account-controlled Budget line requires an admitted Company COA Account. The
product API accepts a readable Project Code and Account semantic/code reference;
EOS resolves them to internal UUIDs and validates Tenant, Company, effective
date, fiscal year, currency, and active authority.

Browser clients never submit or display internal Project UUIDs as business
identity. Project Code remains the user-facing reference.

### 3.5 Available authority has one canonical partition and formula

For each Mother Account line, the approved authority is partitioned explicitly:

```text
approved authority
= mother direct limit
 + sum(active child allocation limits)
 + unallocated pool
```

`CHILD_ONLY` requires `mother direct limit = 0`. `MOTHER_AND_CHILD` permits a
positive Mother direct limit. An unallocated pool is authority available for a
future approved allocation, not spendable authority.

For the Mother direct partition:

```text
mother direct available
= mother direct limit
 - mother direct outstanding commitments
 - mother direct posted actual
```

For each child allocation:

```text
child available
= child allocation limit
 - child outstanding commitments
 - child posted actual
```

The same amount cannot exist in more than one partition. Moving authority among
the Mother, a child, and the unallocated pool is an approved transfer, not an
in-place edit. Consequently, child allocation does not leave the same amount
available for direct Mother spending.

When a committed transaction posts, the same transaction atomically consumes
the outstanding commitment and advances posted actual. The amount is not
subtracted twice. Canceled, rejected, expired, or invalidated work releases only
its own remaining commitment through an immutable release event.

The fast balance is a projection. Approved Budget revisions, immutable
commitment events, and PostedJournal lineage remain sufficient to rebuild it.

### 3.6 Control occurs before and during accounting

| Business boundary | Required Budget behavior |
| --- | --- |
| Project or annual budget draft | No spending authority and no reservation |
| Final business approval | Create a reservation only when Project, Account, currency, and amount are exact and approved |
| Spend execution | Create or promote to a hard commitment before money is spent |
| Voucher submission | Revalidate exact Project, Account, commitment, amount, currency, and latest authority |
| Journal posting | Atomically consume the commitment and project the Posted actual |
| Rejection/cancellation | Release the unconsumed amount idempotently |

If the proposal cannot determine an Account unambiguously, EOS requests explicit
user review before the reservation is created. A later Voucher cannot silently
switch to an unrelated Account or Project.

### 3.7 Budget amendments are approval-governed

The admitted amendment kinds are:

- `INITIAL`: first approved authority for an annual book or Project/Account;
- `INCREASE`: append authority after approved additional-budget justification;
- `DECREASE`: reduce only the uncommitted and unposted remainder;
- `TRANSFER`: atomically decrease one control key and increase another;
- `POLICY_CHANGE`: append a future-effective posting-policy revision without
  changing historical Budget or Journal facts.

Every amendment references the exact current Budget and binding revision.
Concurrent stale requests fail with a typed conflict. A transfer is one business
operation: both sides commit or neither side commits.

Every request line also carries one explicit allocation target:

- `MOTHER_DIRECT`: create or change the Mother Project's direct-spend limit;
- `CHILD_PROJECT`: create or change the named child Project binding;
- `UNALLOCATED_POOL`: retain authority for a later approved allocation.

`MOTHER_DIRECT` is invalid under `CHILD_ONLY`. A Mother budget increase may update
the annual envelope and one or more explicitly named child bindings in the same
EOS transaction. It never distributes money implicitly to every linked child.
Unchanged children keep their current binding revisions.

### 3.8 Mother P&L is explicit and non-duplicating

When `MOTHER_AND_CHILD` is active, Mother Project reporting exposes three
separate values:

- `DIRECT`: Budget and actual attributed directly to the Mother Project;
- `CHILDREN`: rollup of the permitted descendant Projects;
- `CONSOLIDATED`: `DIRECT + CHILDREN` with each source Journal counted once.

Querying a child continues to return only that child's own P&L unless an
authorized hierarchy rollup is requested. A consolidated Mother result cannot
be added to its child results again in another platform total. Projection source
keys and watermarks enforce that non-duplication rule.

### 3.9 No fixture-driven Budget authority

Product code may not contain fixed Tenant, Company, Project, Account, fiscal
year, amount, ratio, or Mother Project identifiers. Test and live-journey seed
data may prepare requests only through protected product APIs. Authority always
comes from EOS, WC approval evidence, and fresh OA authorization.

Both posting modes use the same Budget, binding, commitment, Voucher, Journal,
projection, and authorization services. The mode is approved policy data, not a
separate service, queue, executor, Tenant branch, or demo path. Mode-specific
behavior is selected by the admitted policy revision and covered by the same
product contracts.

## 4. Persistence and Ownership

EOS owns all Budget business authority and execution state.

| Structure | Disposition | Responsibility |
| --- | --- | --- |
| `eos_budget_book` | New | Annual Company/Fiscal-Year identity, Mother Project reference, lifecycle, immutable posting-policy revision/effective date, and current approved book revision |
| `eos_budget_request` | New | Stable request identity, amendment kind, requester, status, and current revision pointer |
| `eos_budget_request_revision` | New | Immutable request header snapshot and exact source/current-authority references |
| `eos_budget_request_line` | New | Immutable Project/Account/currency/amount and `MOTHER_DIRECT`/`CHILD_PROJECT`/`UNALLOCATED_POOL` target lines for one request revision |
| `eos_budget` | Reuse | Immutable approved monetary authority revisions |
| `eos_project_budget_binding` | Reuse | Immutable approved Mother-direct and child-Project allocation revisions |
| `eos_budget_commitment` | New | Reservation, commitment, consumption, release, expiry, idempotency, and source lineage |
| `eos_budget_execution_projection` | New | Rebuildable partitioned approved/unallocated/reserved/committed/posted/available read model and watermarks |
| `eos_project_pnl_projection` | Reuse | Project P&L query projection with Mother `DIRECT`, `CHILDREN`, and `CONSOLIDATED` views; never independent Budget authority |

The implementation Slice must recheck the current migration inventory before
reserving numbers. Table names above are canonical ownership names; a change is
allowed only when source constraints require it and the As-Built records the
reason. All proposed names fit the PostgreSQL identifier limit.

No second queue is added. Existing WC approval, EOS outbox, generalized
wait/event, RuntimeJob resume, and protected private-attachment boundaries are
reused.

## 5. Lifecycle Contracts

### 5.1 Annual budget book

```text
DRAFT -> SUBMITTED -> ACTIVE -> CLOSING -> CLOSED
                     \-> REJECTED
```

- `REJECTED` and `CLOSED` are terminal.
- A correction after rejection is a new request revision or copied request, not
  mutation of the terminal approval case.
- Closing blocks new reservations but allows settlement, release, and projection
  rebuild of existing commitments.
- A posting-policy change is effective-dated and requires a fresh
  `BUSINESS_FORMAL` proof. It is not a lifecycle shortcut.
- `MOTHER_AND_CHILD -> CHILD_ONLY` is rejected while the Mother has outstanding
  commitments, submitted Vouchers, or future-effective direct allocations.
- Historical Mother Journals remain valid after a policy change; only new
  commitments and postings follow the new effective revision.

### 5.2 Budget request

```text
DRAFT -> SUBMITTED -> APPROVED
                   -> RETURNED_FOR_CORRECTION -> DRAFT(new immutable revision)
                   -> REJECTED
```

Only an explicitly submitted immutable revision can be approved. Approval proof
must bind the request revision hash, every line hash, current authority revision,
and approval policy revision.

### 5.3 Commitment

```text
RESERVED -> COMMITTED -> CONSUMED
    |           |
    +-----------+-> RELEASED
    +--------------> EXPIRED
```

`CONSUMED`, `RELEASED`, and `EXPIRED` are terminal for that commitment version.
Partial posting creates an exact remaining amount and preserves all source
lineage.

## 6. Authorization and Separation of Duties

The minimum product actions are:

| Action | Purpose |
| --- | --- |
| `finance:budget:request` | Create and revise an annual or Project budget request |
| `finance:budget:submit` | Submit an immutable request revision |
| `finance:budget:approve` | Decide the governed Budget approval case |
| `finance:budget:control` | Reserve, commit, release, and reconcile authority |
| `finance:budget:read` | Read permitted Budget and execution projections |

- Requester and final approver are different principals by default.
- Budget approver and accounting poster remain independently authorized roles.
- Tenant administrators can assign roles but do not gain financial approval by
  administrative status alone.
- Every protected decision revalidates active OA membership, Company scope,
  Project entitlement, and relevant action.
- Cross-Tenant, cross-Company, stale-revision, inactive-Project, and closed-period
  access fails closed.
- Payroll privacy and Project P&L difference-attack guards remain unchanged.

## 7. Product API and Operation Identity

New operations follow `<DOMAIN>.<BUSINESS_OBJECT>.<ACTION>`:

```text
FINANCE.BUDGET_BOOK.CREATE
FINANCE.BUDGET_BOOK.GET
FINANCE.BUDGET_BOOK.REVISE
FINANCE.BUDGET_REQUEST.CREATE
FINANCE.BUDGET_REQUEST.REVISE
FINANCE.BUDGET_REQUEST.SUBMIT
FINANCE.BUDGET_REQUEST.GET
FINANCE.BUDGET_REQUEST.LIST
FINANCE.BUDGET_COMMITMENT.RESERVE
FINANCE.BUDGET_COMMITMENT.COMMIT
FINANCE.BUDGET_COMMITMENT.RELEASE
FINANCE.BUDGET_EXECUTION.GET
FINANCE.BUDGET_EXECUTION.REBUILD
```

Existing `FINANCE.BUDGET.COMMIT`, `FINANCE.BUDGET.GET`, and Project Budget
binding operations remain compatibility contracts for approved-state replay.
New Web and IA flows use the product request/finalizer boundary rather than
calling approved-state internals directly.

## 8. User Experience Boundary

### 8.1 Annual and Project budget preparation

- Platform/Tenant setup exposes annual budget-book creation only to authorized
  finance users.
- Project application and amendment screens provide an Account budget grid with
  Account code/name, currency, approved amount, effective period, and rationale.
- Total budget is derived from lines and cannot be typed independently as a
  conflicting authority.
- The Mother Project and Company are authority-derived and not free-form browser
  inputs.
- The approved posting policy is visible with its effective date. Only an
  authorized policy-amendment flow may request a change.
- Child creation uses the normal Project application UX but resolves its active
  Mother and approved annual book server-side, then collects explicit Account
  allocations for the child `BUSINESS_FORMAL` decision.

### 8.2 Budget control and amendment

- Project users see approved, reserved, committed, posted, and available amounts
  by Account and period according to their scope.
- Finance users see Mother direct limit, child allocations, unallocated pool,
  and the invariant total on one Account row.
- A budget shortage offers an increase or transfer request; it never bypasses
  the control by editing a Journal or Project total.
- The approval inbox shows request kind, current and proposed amounts, affected
  Project Code, Account, attachment evidence, and resulting availability.
- Rejection requires a reason and preserves decision time and approver lineage.
- Mother P&L presents `DIRECT`, `CHILDREN`, and `CONSOLIDATED` explicitly so a
  user cannot mistake a rollup for another independently postable amount.

### 8.3 IA and Agent Tool boundary

IA may create a Budget request draft or query Budget availability through the
same AE facade used by menus. It stops for explicit user review and submission.
It cannot approve, reserve, or change authority from model output alone.

Future NSL activation uses the same product operations and capability registry;
no Budget-specific hidden executor or fixture path is admitted.

## 9. Concurrency, Replay, and Rebuild

- Availability-changing commands serialize or use equivalent compare-and-swap
  protection on the exact canonical control key.
- Projection lag can never authorize overspend; admission reads authoritative
  Budget and commitment state in the same transaction.
- Business operation IDs and semantic hashes make exact replay idempotent.
- Same ID with different semantics fails closed.
- Restart preserves submitted requests, approval waits, commitments, and
  projection watermarks.
- Projection rebuild reads immutable Budget revisions, commitment lineage, and
  PostedJournal lineage and produces the same result.
- Outbox ACK loss may repeat delivery but cannot duplicate authority,
  commitments, or actuals.

## 10. Slice Plan

### W80-CA00S.1: Source Audit and Canonical Budget Contract Freeze

Reconcile the current Budget, Project hierarchy, Project binding, approval,
Journal, P&L, API, and migration inventory. Freeze identities, lifecycle,
operations, posting policies, hierarchical partition formulas, authorization
actions, projection formulas, and compatibility.

**As-Built:** CLOSED on 2026-12-11. The source-backed EOS entry head is `2566`.
The frozen machine-readable contract reserves additive migrations `2567` through
`2570`, preserves existing Budget and binding SoRs, and corrects the legacy
capacity interpretation: only the latest revision of each binding identity is
current authority, while a new Budget revision never implies child rebinding.
Focused source/contract and historical Budget regression passed without a
product runtime or database change.

### W80-CA00S.2: Annual Budget Book, Mother Project, and Delegated Child Lifecycle

Implement Company/Fiscal-Year uniqueness, the standard Project-application and
committee path for the Mother Project, authority-derived lookup, non-postable
default, approved `CHILD_ONLY`/`MOTHER_AND_CHILD` policy, delegated child
`BUSINESS_FORMAL` activation, effective-date changes, replay, and restart.

**As-Built:** CLOSED on 2026-12-11. Migration
`2567_eos_annual_budget_book` adds one immutable, effective-dated annual Budget
Book per Company/Fiscal-Year and references only an active committee-approved
root Mother Project with an effective Company binding. The existing Project,
BUSINESS_FORMAL proof, OA authorization, EOS business transaction, and outbox
SoRs are reused. `CHILD_ONLY` and approved `MOTHER_AND_CHILD` revisions,
terminal close, exact replay, restart reconstruction, fail-closed API paths,
and OpenAPI composition are covered. Delegated-child approval and atomic Budget
binding remain owned by `.4`; no child fan-out or spending authority was added.
EOS Slice Gate passed with statement `96.70%` and branch `94.64%`.

### W80-CA00S.3: Budget Request, Immutable Revision, and Account Lines

Implement draft/review/revision persistence for `INITIAL`, `INCREASE`,
`DECREASE`, `TRANSFER`, and `POLICY_CHANGE`, with COA resolution, attachment
lineage, and exact semantic hashes. Each line identifies `MOTHER_DIRECT`,
`CHILD_PROJECT`, or `UNALLOCATED_POOL`, and child allocation never relies on
implicit fan-out.

**As-Built:** CLOSED on 2026-12-11. Migration
`2568_eos_budget_request_revision` adds one mutable request aggregate with
append-only immutable revisions and explicit Account allocation lines. Exact
Budget Book revision, effective fiscal year, Company binding, active Project
hierarchy, current COA Account, posting policy, attachments, revision pairs,
and semantic hashes are resolved server-side. Draft replay, owner-only
revision, explicit submit, restart reconstruction, policy change, balanced
transfer, fail-closed OA authorization, OpenAPI composition, and identifier
length are covered. Approval cases and approved Budget/binding activation
remain owned by `.4`; no queue or spending authority was added. EOS Slice Gate
passed with statement `96.71%` and branch `94.72%`.

### W80-CA00S.4: Approval Finalizer and Approved Authority Activation

Connect WC `BUSINESS_FORMAL`, fresh OA authorization, SoD, immutable
`eos_budget`/binding revisions, Mother and selected-child atomic activation,
outbox, correction/rejection, and exact replay.

**As-Built:** CLOSED on 2026-12-11. A submitted immutable Budget request
revision now starts one deterministic generic `BUSINESS_FORMAL` approval case,
projects the active stage through the existing WC adapter, and binds the case to
the exact request revision. Final activation admits only a final approval proof
whose operation, payload hash, policy hash, business operation, tenant, and
request revision all agree. Fresh OA `finance:budget:approve` authority and
requester/approver SoD are revalidated immediately before activation.

The finalizer atomically appends approved `eos_budget`, selected
`eos_project_budget_binding`, or effective-dated Budget Book policy revisions
inside the parent EOS business transaction. Exact replay returns the existing
result, while stale authority, mixed binding identities or modes, capacity
overflow, cross-Tenant scope, revocation, and partial transactions fail closed.
No migration, queue, or scenario-specific product path was added. The existing
capacity guard was corrected to count only the latest revision of each binding
identity across Budget revisions.

Checkpoint #1 passed against isolated schemas in the actual `nex_eos_test`,
`nex_wc_test`, and `nex_oa_test` databases, including migration admission,
approval persistence, atomic activation, exact replay, cross-Tenant denial, and
schema cleanup. EOS Slice Gate evidence records `2,998 passed`, `82 skipped`,
statement `96.72%`, and branch `94.74%`, preserving and exceeding the `.3`
coverage baseline. Contract validation, transition audit, product dependency
audit, Ruff, and zero-residue checks passed.

**Checkpoint #1:** actual EOS/WC/OA PostgreSQL schema, approval, replay, and
cross-Tenant gate.

### W80-CA00S.5: Commitment and Concurrent Availability Control

Implement reservation, commitment, release, expiry, partial consumption,
authoritative Mother/child partition admission, and concurrent overspend or
double-allocation prevention.

**As-Built:** CLOSED on 2026-12-11. Migration
`2569_eos_budget_commitment` adds one authoritative commitment aggregate with
immutable Book, Budget, binding, Project, Account, source, and operation
lineage. Book and Budget versions remain separate. Protected reserve, commit,
partial/full consume, release, expire, and get operations use fresh OA
authority and the existing EOS business transaction/outbox boundary.

Exact Budget and binding authority rows are locked before availability is
calculated, preventing concurrent Account-budget or Project-binding overspend.
`CHILD_ONLY` rejects Mother direct commitments and `MOTHER_AND_CHILD` requires
an explicit Mother binding. Exact replay, restart reconstruction, stale
revision, source reuse, expiry, revocation, malformed input, and terminal-state
branches fail closed. An actual `nex_eos_test` PostgreSQL smoke proved that two
concurrent `700.0000` reservations against `1000.0000` authority admit exactly
one and reject one with typed `409`, followed by verified schema cleanup. EOS
Slice Gate passed with `3,012 passed`, `83 skipped`, statement `96.77%`, and
branch `94.82%`; the new domain and API modules each reached statement/branch
`100%`.

### W80-CA00S.6: Voucher, Journal, and Execution Projection Integration

Revalidate Voucher submissions, atomically consume commitments during Journal
posting, project posted actuals, and prove deterministic rebuild plus
non-duplicating Mother `DIRECT`/`CHILDREN`/`CONSOLIDATED` P&L.

**As-Built:** CLOSED on 2026-12-11. Migration
`2570_eos_budget_execution_projection` binds optional exact commitments to
immutable VoucherCandidate lines, adds append-only Journal consumption lineage,
and adds a rebuildable Budget execution projection. An active Budget Book
requires every Expense line to resolve the exact current Company, Book,
Project, Project Code, Account, currency, amount, and committed authority;
legacy Companies without an active Book retain their existing behavior.

The existing atomic Journal posting transaction consumes admitted commitments
after Journal staging and before candidate/document settlement. CAS loss aborts
the complete transaction, while exact replay creates neither another
consumption nor another actual. `DIRECT`, `CHILDREN`, and `CONSOLIDATED` views
derive from approved authority and immutable consumption without double
counting. Actual `nex_eos_test` PostgreSQL posting and replay passed with schema
cleanup. EOS Slice Gate passed with `3,024 passed`, `84 skipped`, statement
`96.78%`, and branch `94.83%`; both new execution modules reached
statement/branch `100%`.

### W80-CA00S.7: AE Web, IA, and Project Budget Experience

Add annual book, Account grid, availability, amendment, approval, and Project
application integration through one AE facade, with user-facing Project and
Account codes, posting-policy visibility, partitioned allocation editing, and no
browser-owned authority.

**As-Built:** CLOSED on 2026-12-11 without a database migration. One
owner-scoped AE facade now derives the browser Tenant/requester, resolves an
authorized Company, reloads the current EOS Budget Book and revision, and
exposes annual Book, execution, owner-request, amendment, submit, and approval
handoff contracts. The authenticated `Project 예산` view presents Project and
Account codes, `CHILD_ONLY`/`MOTHER_AND_CHILD`, `DIRECT`/`CHILDREN`/
`CONSOLIDATED`, partitioned availability, balanced transfer editing, and owner
requests without exposing internal authority identifiers.

Checkpoint #2 admitted the actual AE/EOS/WC/OA test database heads, passed the
protected Budget PostgreSQL matrix, and retained two numbered authenticated
Playwright screenshots. AE Slice Gate passed with `7,662 passed`, `57 skipped`,
statement `96.33%`, and branch `94.24%`; AE Web regressions passed `442` Node
tests and `246` React tests. Detailed evidence is recorded in
`docs/slices/mybee_phase1_w80_ca00s7_project_budget_experience.md`.

**Checkpoint #2:** actual AE/EOS/WC/OA PostgreSQL and authenticated Playwright
acceptance for `CHILD_ONLY`, `MOTHER_AND_CHILD`, initial budget, delegated child
activation, increase, transfer, shortage, policy change, and rejection.

### W80-CA00S.8: Protected Closure and As-Built

Run restart, replay, concurrent control, ACK-loss, cross-Tenant, rebuild,
numbered screenshot, zero-residue, and Repository Full Gate acceptance. Record
the exact migration, operation, capability, and release-set evidence.

**As-Built:** CLOSED on 2026-12-11 without a database migration, new table, or
new queue. The protected closure admits 17 canonical Budget operations across
five OA scopes and freezes release-set digest
`sha256:01d87267fa33f445a80b44922235d573c0a479a36a2beba58e204a7cd381213e`.
Focused regression, three actual EOS PostgreSQL smokes, authenticated desktop
and mobile Playwright acceptance, restart/replay/ACK-loss/cross-Tenant and
concurrent-control matrices, deterministic projection rebuild, and zero AE,
EOS, OA, or WC schema residue passed. No remote provider or secret was used.

Exact-head Repository Full Gate run `w80-ca00s8-full-20261211-r4` passed under
profile `ca00i7`: 1,967 test files, 3,271.074 seconds, statement `96.0139%`, and
branch `94.5345%`. Contract, ownership, immutable lock, WC clock, and canonical
loopback-inventory drift found during the gate were reconciled and the complete
gate was rerun successfully. Detailed retained evidence is recorded in
`docs/slices/mybee_phase1_w80_ca00s8_protected_closure.md`.

### W80-CA00S.8A: Approved Budget Authority Database Immutability Hardening

Close the remaining difference between service-level versioned inserts and the
database-enforced immutability already applied to Budget request revisions,
Budget Journal consumption, and PostedJournal.

**As-Built:** CLOSED on 2026-12-11. Migration
`2571_eos_budget_authority_immutability` adds one shared mutation-rejection
function and `BEFORE UPDATE OR DELETE` triggers to `eos_budget_book`,
`eos_budget`, and `eos_project_budget_binding`. Historical approved authority
can now change only by inserting the next version. The migration adds no table,
queue, API field, or provider dependency.

Actual `nex_eos_test` PostgreSQL acceptance rejected all six UPDATE/DELETE
combinations and retained every source row. EOS Slice Gate passed with 3,025
tests, 85 skips, statement `96.78%`, and branch `94.83%`. The active release-set
digest is
`sha256:5d37675d7e2ba37d592689ff2547604a189e663f5b5e5ea1aa75b7cda2d4a603`.
Detailed evidence is recorded in
`docs/slices/mybee_phase1_w80_ca00s8a_budget_authority_immutability.md`.

### W80-CA00S.8B: Project Application Budget Intent and Product Workflow Closure

The design reconciliation
`NeX_MyBee_W80_CA00S_8B_CA01_Composite_Project_Approval_and_Initial_Budget_Authority_Design_Reconciliation_v1.0.md`
and active controlled amendment
`NeX_MyBee_W80_CA00S_8B_Project_Application_Budget_Intent_and_Product_Workflow_Closure_v1.1.md`
take precedence only for Project-application Budget planning, composite initial
approval, and deterministic initial authority activation. They introduce
hash-bound ROUGH and ACCOUNT_DETAILED `ProjectBudgetIntent` modes without
weakening the existing BudgetRequest ACTIVE-Project guard. One Project approval
case includes an explicit human finance stage for every positive initial
Budget. Exact detailed authority finalizes atomically with Project activation;
ROUGH remains non-spendable until finance-authorized detail admission. Separate
Budget BUSINESS_FORMAL cases are reserved for later amendments, and no spending
is admitted before approved Budget bindings exist. The unchanged v1.0
predecessor is historical under `HISTORY/` and has no implementation authority.

## 11. Acceptance Invariants

W80-CA00S closes only when all of the following hold:

1. one active annual budget book and Mother Project exist per Company/Fiscal-Year;
2. shell creation alone grants no spending authority;
3. `CHILD_ONLY` is the default and rejects Mother direct posting;
4. `MOTHER_AND_CHILD` permits direct Mother posting only within an explicitly
   approved `MOTHER_DIRECT` limit;
5. approved Account budgets, posting policies, and Project bindings are
   immutable, effective-dated revisions;
6. Mother direct, child allocation, and unallocated partitions sum exactly to
   the approved Account authority and cannot be spent twice;
7. child creation uses the normal Project identity/lifecycle and a separate
   `BUSINESS_FORMAL` decision without repeating annual committee approval;
8. Project Code and Account code/name are the user-facing identities;
9. concurrent requests cannot overspend the same control key;
10. proposal, spend, Voucher, and Journal checkpoints preserve one exact lineage;
11. posting consumes a commitment without double-counting actuals;
12. increase, decrease, transfer, and posting-policy change require fresh
    approval and exact current revision authority;
13. Mother `DIRECT`, `CHILDREN`, and `CONSOLIDATED` P&L count each source once;
14. PostedJournal remains insert-only and is never used as a Budget draft;
15. P&L and execution projections are rebuildable and cannot authorize spend;
16. requester/approver SoD, OA revocation, and Tenant/Company/Project isolation
    fail closed;
17. restart, replay, ACK loss, partial failure, and projection rebuild are
    deterministic;
18. no Tenant, Company, Project, Account, year, amount, ratio, or operating-mode
    fixture appears in product code;
19. both `CHILD_ONLY` and `MOTHER_AND_CHILD` pass actual PostgreSQL and protected
    Playwright acceptance;
20. Repository Full Gate passes with retained evidence and zero secret leakage.

## 12. Non-Goals and Backlog

- a complete HR/payroll budget-planning suite;
- purchase-order, MRP, or BOM planning beyond the admitted Budget control key;
- forecast scenarios, rolling forecast, or statistical demand planning;
- distributed multi-host consensus or HA Budget locking;
- automatic FX forecasting or unapproved cross-currency conversion;
- changing immutable historical PostedJournal rows;
- replacing WC approval, OA authorization, EOS Project, or Company COA SoRs;
- forcing every Account to have a dedicated child Project;
- forcing a small Company to create child Projects when an approved
  `MOTHER_AND_CHILD` policy and Mother direct limit are sufficient.

These capabilities may extend the same authority and projection contracts in a
later Wave without changing the W80-CA00S separation between Budget,
commitment, and accounting fact.
