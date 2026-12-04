# NeX MyBee W80-CA00O Project Application, Committee Approval, and Active Project Handoff Closure v1.0

**Status:** CLOSED / AS-BUILT VERIFIED 2026-12-05

**Predecessor:** W80-CA00N.6C

**Boundary:** owner-scoped Project application draft -> explicit submission ->
WC committee approval -> EOS ACTIVE Project materialization -> OA entitlement
and AE Project Agent synchronization -> Project-scoped proposal, spend,
evidence, VoucherCandidate, and Journal journey

**Database migration:** None planned. Existing EOS Project application,
revision, Project, membership, code-counter, and lifecycle-outbox structures;
WC BUSINESS_FORMAL approval structures; OA Project entitlement structures; and
AE Project Agent synchronization structures remain authoritative. The missing
application-list contract is implemented as a bounded query over existing EOS
rows. Implementation must stop for a storage decision if the existing immutable
revision cannot preserve applicant, owner, Project Manager, initial-member, and
hierarchy semantics without mutation.

## 1. Purpose

The installed Tenant-to-Journal journey currently provisions Tenant,
organization, users, authority, and accounting master data, but directly seeds
an already ACTIVE Project, membership, Project entitlement, and Project Agent
synchronization state before the business journey starts. The AE Web Project
surface only lists Projects in which the current user is already an ACTIVE
member. It does not provide the Project application, revision, submission, or
committee-decision experience needed to create that Project through the
product.

The source already contains the core W30/W40 business behavior:

- an immutable Project application request code and append-only revisions;
- independent applicant, Project owner, and Project Manager identities;
- multiple initial members and fresh OA subject validation;
- explicit DRAFT submission and WC BUSINESS_FORMAL committee approval;
- terminal rejection and atomic final approval;
- registration-code allocation and ACTIVE Project creation;
- EOS lifecycle outbox delivery to OA entitlement and AE Project Agent
  synchronization.

This amendment does not create a second Project workflow. It closes the
OpenAPI/facade/UI/installed-composition gaps around that existing behavior and
removes the ACTIVE Project shortcut from the protected live journey.

## 2. Source-Backed Entry Findings

### 2.1 Existing authoritative capability

The following existing capabilities are retained:

| Capability | Existing owner | Decision |
| --- | --- | --- |
| Project application DRAFT and revision | EOS | Reuse |
| Request and registration code allocation | EOS | Reuse |
| Applicant, owner, PM, and initial members | EOS immutable application revision | Reuse |
| Active-subject validation | EOS through fresh OA authority | Reuse |
| Committee approval policy and case | EOS + WC BUSINESS_FORMAL | Reuse |
| Sequential human decision evidence | WC | Reuse |
| ACTIVE Project and initial membership | EOS | Reuse |
| Project-Code entitlement | EOS outbox -> OA inbox | Reuse |
| Project Agent synchronization | EOS outbox -> signed AE lifecycle delivery | Reuse |
| Current user's ACTIVE Projects | EOS -> signed AE Project facade | Reuse |

Direct `PROJECT.PROJECT.CREATE` remains retired from the canonical product
runtime. A Project may become ACTIVE only through an approved Project
application.

### 2.2 Contract drift to close first

The runtime Project application command already accepts
`project_owner_subject_id`, `project_manager_subject_id`, and
`initial_members`, but the current EOS OpenAPI command schemas do not expose
those fields. The current EOS API also supports create, get, revise, submit,
and request-approval operations but has no bounded Project application list
operation.

Before an AE facade or browser is added, implementation must therefore:

1. align the OpenAPI create/revise schemas with the admitted runtime command;
2. add `PROJECT.APPLICATION.LIST` as an owner-scoped, paginated, stable-order
   read over existing EOS records;
3. keep applicant identity server-derived from the authenticated subject;
4. expose no all-Tenant application collection to an ordinary user;
5. preserve stable request and registration code identities in every
   projection.

These changes require no new database table or migration.

## 3. Canonical Ownership and Trust Boundary

| Concern | Owner | Rule |
| --- | --- | --- |
| Project application and revisions | EOS | Business SoR, append-only revisions |
| Applicant identity | OA session -> EOS | Derived from authenticated subject, never browser-selected |
| Owner, PM, initial members | EOS application revision | Explicit, immutable per revision, OA-validated |
| Committee policy | EOS | Active `PROJECT_APPLICATION` approval policy |
| Human committee decisions | WC | Ordered BUSINESS_FORMAL evidence |
| Project registration code and lifecycle | EOS | Atomic finalization authority |
| Project membership | EOS | Business membership SoR |
| Project authorization | OA | Project-Code entitlement decision SoR |
| Project Agent lifecycle | AE | EOS lifecycle event consumer |
| User-facing application facade | AE API | Session-bound, typed, bounded projection |
| Forms and approval views | AE Web | Presentation only |

The browser never supplies Tenant identity, applicant identity, approval proof,
Project registration code, entitlement state, or Agent synchronization state.
Service calls use signed service trust and fresh user authority.

## 4. Project Application Contract

### 4.1 Identity and lifecycle

The existing lifecycle remains:

```text
DRAFT -> SUBMITTED -> APPROVED
                   -> REJECTED
```

- DRAFT may be revised only by its applicant and only with an exact expected
  version.
- SUBMITTED binds the exact immutable revision and cannot be edited.
- REJECTED is terminal and creates no Project.
- APPROVED is terminal for the application and references the newly created
  ACTIVE Project.
- A corrected rejected request is created by an explicit copy-to-new-DRAFT
  action in a future usability Slice, not by reopening the terminal record.

The Project request code remains `<TENANT4>R<YY><NNNN>`. Final approval
allocates `<TENANT4><PURPOSE><YY><NNNN>` as the registration Project Code.
UUIDs remain internal foreign keys and are not the primary user-facing
identity.

### 4.2 Applicant, owner, PM, and members

Applicant, Project owner, and Project Manager are independent principals. The
authenticated user is the applicant. The owner and PM are selected explicitly
from active same-Tenant OA subjects and may differ from the applicant and from
each other.

The initial-member editor supports multiple rows with one of `OWNER`,
`MANAGER`, `MEMBER`, or `VIEWER`. EOS continues to normalize required owner and
manager roles into the exact member set. Duplicate subjects, conflicting roles,
unknown subjects, inactive subjects, cross-Tenant subjects, and more than the
admitted member limit fail closed.

The UI may validate rows before submission and show row-level diagnostics, but
the authoritative create/revise command is atomic. It must not silently admit
only the valid subset because committee approval must bind the exact intended
membership set.

### 4.3 Hierarchy and company fields

The application continues to require exactly one admitted Project hierarchy
target: a Mother Project or NVT Project. Company, purpose type, name, start/end
date, and currency remain part of the immutable revision. The AE facade must
resolve user-friendly hierarchy, company, and subject labels while sending
stable authority identities to EOS.

## 5. AE Facade and Web Experience

### 5.1 Protected AE facade

The AE API adds session-bound routes for:

- list the current applicant's applications with state filters and pagination;
- create a DRAFT;
- read one owner-scoped application;
- append a DRAFT revision;
- submit the exact DRAFT version;
- request committee approval using an active EOS policy;
- read the approved Project handoff/readiness projection.

The AE facade delegates to canonical EOS operations and does not persist a
parallel Project application read model. Error mapping distinguishes invalid
input, inactive member, authority denial, optimistic conflict, unavailable
dependency, and terminal state.

### 5.2 Project navigation

The existing first-level `Project` menu is split into two children:

1. `My Projects`: current subject's ACTIVE Project membership list;
2. `Project Applications`: applicant-owned DRAFT, SUBMITTED, APPROVED, and
   REJECTED applications plus a new-application command.

The application list shows request code, name, purpose, PM, submitted time,
state, current committee stage, and approved Project Code when available. A
new application form keeps applicant identity read-only, exposes owner and PM
separately, and supports multi-member selection with explicit roles.

The browser must not display internal UUIDs or raw JSON as the normal business
experience.

### 5.3 Committee approval projection

Project application approval appears in the existing approval inbox as a typed
BUSINESS_FORMAL projection. It displays:

- request code and Project name;
- applicant, owner, PM, and initial-member summary;
- purpose, hierarchy, company, dates, and currency;
- current stage, required role, prior decisions, and remaining stages;
- approve and reject commands with a mandatory rejection reason.

Only the current stage is actionable. Later stages are not activated or shown
as pending actions before the prior stage is approved. Requester self-approval,
stale authority, duplicate decision, wrong stage, cross-Tenant access, and
inactive approver all fail closed.

## 6. Final Approval and Active Project Handoff

The final committee approval must preserve the existing atomic and asynchronous
boundaries:

1. WC records the terminal approval evidence.
2. EOS verifies the exact application revision and approval proof.
3. EOS atomically allocates the registration Project Code, creates the ACTIVE
   Project, and materializes the approved initial memberships.
4. EOS writes lifecycle/outbox events in the same authoritative transaction.
5. OA consumes the Project-Code membership entitlement event.
6. AE consumes the Project lifecycle event and creates or activates the PA.

`APPROVED` does not mean that every asynchronous consumer is ready. The AE
handoff projection distinguishes:

- `PROJECT_ACTIVE`;
- `AUTHORITY_SYNC_PENDING` / `AUTHORITY_IN_SYNC`;
- `AGENT_SYNC_PENDING` / `AGENT_IN_SYNC`;
- bounded failed/dead-letter diagnostics.

The Project becomes eligible for the subsequent proposal journey only when the
EOS Project is ACTIVE and both OA authority and AE Project Agent synchronization
are in sync. No browser polling result may fabricate readiness.

## 7. Installed Live-Journey Reconciliation

The protected journey may continue to provision prerequisite Tenant,
organization, users, roles, groups, legal entity, chart of accounts, approval
policy, and other master data. It must stop seeding:

- an ACTIVE Project;
- Project membership;
- OA Project entitlement;
- Project Agent or its synchronization state.

The installed journey then executes:

1. applicant login and Project DRAFT creation;
2. draft revision with independent PM and multiple initial members;
3. explicit submission and committee-approval request;
4. ordered committee approval and a separate terminal-rejection variant;
5. ACTIVE Project and registration Project Code observation;
6. OA entitlement and AE PA synchronization readiness;
7. the existing proposal, spend, evidence, VoucherCandidate, accounting
   approval, NSL WRITE, and immutable Journal journey using that newly approved
   Project Code.

Project application and committee approval do not require a remote model
provider. The downstream IA natural-language proposal path may use the admitted
generation provider, but both menu and IA paths converge on the same Project
authority.

## 8. Slice Plan

### W80-CA00O.1: Project Application Contract and List Closure

- align EOS OpenAPI create/revise schemas with owner, PM, and initial members;
- add owner-scoped paginated `PROJECT.APPLICATION.LIST`;
- prove stable ordering, state filtering, owner isolation, and contract parity.

**As-Built:** Implemented. The evidence index is
[`mybee_phase1_w80_ca00o1_project_application_contract_and_list_closure.md`](../../slices/mybee_phase1_w80_ca00o1_project_application_contract_and_list_closure.md).

### W80-CA00O.2: AE Project Application Facade

- add signed, session-bound list/create/get/revise/submit/request-approval
  operations;
- map typed EOS errors and preserve idempotency and optimistic concurrency;
- expose no direct EOS internal route to the browser.

**As-Built:** Implemented. The evidence index is
[`mybee_phase1_w80_ca00o2_ae_project_application_facade.md`](../../slices/mybee_phase1_w80_ca00o2_ae_project_application_facade.md).

### W80-CA00O.3: Project Application Navigation and Draft UI

- split `My Projects` and `Project Applications` under the Project menu;
- implement applicant-read-only, independent owner/PM, hierarchy, company,
  date, currency, and multi-member editing;
- stop at explicit user submission and show user-facing validation.

**As-Built:** Implemented. The evidence index is
[`mybee_phase1_w80_ca00o3_project_application_navigation_and_draft_ui.md`](../../slices/mybee_phase1_w80_ca00o3_project_application_navigation_and_draft_ui.md).

### W80-CA00O.4: Committee Approval and Rejection UX

- project Project applications into the existing approval inbox;
- enforce sequential stage visibility and mandatory rejection reason;
- prove SoD, stale authority, terminal rejection, and replay behavior.

**As-Built:** Implemented. The evidence index is
[`mybee_phase1_w80_ca00o4_committee_approval_and_rejection_ux.md`](../../slices/mybee_phase1_w80_ca00o4_committee_approval_and_rejection_ux.md).

### W80-CA00O.5: Active Project Handoff Readiness

- expose registration Project Code and EOS ACTIVE state;
- compose OA entitlement and AE PA synchronization readiness;
- permit downstream Project-scoped work only after both are in sync.

**As-Built:** Implemented. Approval and downstream readiness remain distinct:
EOS composes the existing Project authorization/Agent synchronization ACK state,
AE validates the authority projection fail closed, and Web exposes `사용 가능`
only when the Project is ACTIVE and both states are `IN_SYNC`. No migration,
queue, or scenario-specific readiness store was added. The evidence index is
[`mybee_phase1_w80_ca00o5_active_project_handoff_readiness.md`](../../slices/mybee_phase1_w80_ca00o5_active_project_handoff_readiness.md).

### W80-CA00O.6: Installed Project Seed Retirement

- remove ACTIVE Project, membership, entitlement, and PA seed shortcuts from
  the canonical installed live journey;
- retain only prerequisite infrastructure and master-data provisioning;
- add residue guards against reintroduction of the shortcuts.

**As-Built:** Implemented. The installed M10 runner now selects the explicit
`MASTER_DATA_ONLY` seed profile. ACTIVE Project, membership, entitlement,
Project Agent, Project work-code, allocation-plan, and Project-scoped
accounting-policy outcomes are no longer seeded. Source admission rejects
reintroduced direct Project outcome calls. The shared historical acceptance
seed keeps its compatible opt-in default, while the installed product journey
remains fail closed until O.7 creates and approves the Project through product
APIs. The evidence index is
[`mybee_phase1_w80_ca00o6_installed_project_seed_retirement.md`](../../slices/mybee_phase1_w80_ca00o6_installed_project_seed_retirement.md).

### W80-CA00O.7: Approved Project Downstream Journey Rebinding

- bind the existing proposal/spend/evidence/voucher/accounting/Journal journey
  to the newly approved Project Code;
- prove lineage from request code through registration code to Journal and P&L
  facts without scenario-specific product branching.

**As-Built:** Implemented. The installed runner now creates and submits a real
Project application, drives sequential committee decisions, waits for the
ACTIVE registration and downstream readiness projection, reads the resulting
EOS authority row, and rebinds the existing accounting journey to that exact
registration Project Code. Project-company selection is tenant-scoped and
final approval creates the existing ProjectCompanyBinding atomically. No
Project outcome seed, scenario Project Code, or new persistence structure was
introduced. Protected multi-service execution remains the O.8 gate. The
evidence index is
[`mybee_phase1_w80_ca00o7_approved_project_downstream_journey_rebinding.md`](../../slices/mybee_phase1_w80_ca00o7_approved_project_downstream_journey_rebinding.md).

### W80-CA00O.8: Protected PostgreSQL, Playwright, and Restart Gate

- run actual EOS, WC, OA, and AE PostgreSQL migration/state smoke;
- capture authenticated applicant, committee, ACTIVE Project, readiness, and
  downstream accounting screens;
- prove restart, replay, ACK loss, concurrent decision, cross-Tenant denial,
  and zero residue;
- run the admitted Repository Full Gate and record coverage evidence.

**As-Built:** Implemented and accepted. The canonical installed journey used
the `MASTER_DATA_ONLY` profile and no Project outcome shortcut. It created
Project request `TB6FR260001`, completed two sequential committee stages,
materialized ACTIVE Project `TB6FD260001`, synchronized four OA Project grants
and one AE Project Agent, activated signed D12 readiness, and completed the
existing proposal-to-Journal journey against that exact Project Code. Actual
OA, AE, WC, and EOS PostgreSQL, Qwen3.8 live generation, authenticated
Playwright, restart/replay, cross-Tenant denial, and zero-residue checks passed.
The exact-head Repository Full Gate passed with statement `96.00%`, branch
`94.73%`, and Full Web Acceptance `6` journeys / `71` checks / `16`
screenshots. The evidence index is
[`mybee_phase1_w80_ca00o8_protected_postgresql_playwright_and_restart_gate.md`](../../slices/mybee_phase1_w80_ca00o8_protected_postgresql_playwright_and_restart_gate.md).

## 9. Acceptance Matrix

W80-CA00O closes only when the repository proves that:

1. the Project menu exposes separate `My Projects` and `Project Applications`;
2. an ordinary applicant can list only the applicant's own applications;
3. create/revise OpenAPI schemas match the runtime owner, PM, and member
   contract;
4. applicant identity is session-derived and cannot be changed by the browser;
5. applicant, owner, and PM can be three different active same-Tenant users;
6. multiple valid initial members are frozen in one exact revision;
7. duplicates, conflicting roles, unknown, inactive, and cross-Tenant members
   fail closed without partial persistence;
8. only DRAFT is revisable and submission binds the exact version;
9. committee stages activate sequentially and requester self-approval is
   denied;
10. rejection is terminal and creates no Project, entitlement, or PA;
11. final approval creates exactly one registration Project Code and ACTIVE
    Project under replay and concurrency;
12. EOS membership, OA Project-Code entitlement, and AE PA state converge
    without a direct seed;
13. downstream proposal work is denied until authority and Agent readiness are
    both in sync;
14. the newly approved Project Code is used through proposal, spend, evidence,
    VoucherCandidate, Journal, and Project P&L lineage;
15. restart and ACK loss do not duplicate the Project, membership, grant, PA,
    application case, or Journal;
16. protected Playwright evidence contains no raw UUID or internal JSON as the
    primary user identity;
17. actual PostgreSQL, Repository Full Gate, coverage, and zero-residue checks
    pass without Project business fixtures.

## 10. Prohibited Shortcuts

The implementation must not:

- restore direct ACTIVE Project creation in the canonical runtime;
- seed Project, membership, entitlement, or PA state in the protected journey;
- add a second Project application table, approval queue, or committee engine;
- infer applicant or Tenant identity from browser payload;
- hardcode Tenant, Project, policy, committee member, approval case, or Project
  Code values in product code;
- partially accept an invalid initial-member set;
- treat EOS approval as complete handoff while OA or PA synchronization is
  still pending;
- use remote generation to decide deterministic approval, code, membership, or
  authority state.

## 11. Implementation Stop Conditions

Implementation pauses for an explicit decision if:

1. the existing EOS revision cannot retain the exact applicant/owner/PM/member
   set;
2. application listing would require an unbounded or cross-Tenant scan rather
   than the existing Tenant/state/index boundary;
3. the active approval policy cannot represent the required committee stages;
4. final approval cannot atomically create the ACTIVE Project and outbox event;
5. OA entitlement or AE PA synchronization requires a scenario-specific path;
6. the canonical live journey cannot remove the ACTIVE Project seed without
   reintroducing a fixture in another service.

## 12. Final Closure

All eight Slices are implemented and verified. The protected installed journey
proves application-owned Project creation and committee approval before any
Project-scoped proposal or accounting work begins. The installed product no
longer seeds an ACTIVE Project, Project membership, entitlement, or Project
Agent. W80-CA00O is therefore CLOSED and admitted as the Project authority
baseline for subsequent W80 work.

