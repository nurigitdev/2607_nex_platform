# NeX MyBee W80-CA00V Agent-to-ERP Canonical Operation and NSL Activation Reconciliation v1.0

> Corrective installed-runtime follow-up: `W80-CA00V.8A` reconciles the
> Product and Accounting Allocation Coordinator activation locks with the
> canonical Capability Registry `v9`. See
> `docs/slices/mybee_phase1_w80_ca00v8a_installed_coordinator_lock_closure.md`.

**Status:** CLOSED / INSTALLED AS-BUILT

**Date:** 2026-12-16

**Predecessors:** W70-CA01, W70-CA02, W80-CA00F, W80-CA00U

**Boundary:** user-facing Web/API inventory -> AE facade and WC-purpose audit ->
Canonical Owner-Service Operation Contract and Handler identity -> NSL
source/admission/runtime truth -> OA, idempotency, evidence, and replay
reconciliation -> staged READ/WRITE activation

**Primary decision:** menu-driven and Agent-driven entry points must converge on
the same Canonical Owner-Service Operation Contract and Handler. This is a
logical contract and an application-service handler inside the existing owner
service, not a new deployment unit, process, worker, or queue. The browser is
not routed through NSL, WC is not promoted into an ERP command bus, and UI CRUD
is not converted into an Agent Skill merely because it changes persisted state.

**Database migration:** Not authorized by this design Slice. Source inventory,
contract reconciliation, operation identity, admission artifacts, and protected
acceptance are addressed first. A later implementation Slice must stop for an
explicit decision if an owner-service schema change is actually required.

## 1. Purpose

NeX Platform separated IA, AE, NSL, WC, and ERP ownership so that an
unstructured user request could be interpreted as typed intent and context,
compiled into a governed plan, and executed deterministically against the ERP
system of record. The installed product now exposes a broad set of working
screens and protected APIs, but the source-backed execution topology is uneven:

- many Web functions call EOS through an AE facade;
- WC coordinates delegation, approval, claim, delivery, and resume;
- only a small set of business capabilities enters `LOCAL_SKILL` and NSL; and
- the historical 18-operation Tool inventory is wider than the current signed
  and runtime-selectable NSL release.

The direct AE-to-EOS path is not itself a defect. It is correct for draft
editing, attachments, catalog projections, administration, and other explicit
user interactions. The architectural gap appears when a business operation
that may be selected from natural language has no canonical operation identity,
no shared product handler, or no admitted NSL binding, causing the Agent and
menu paths to implement or validate the same business semantics differently.

This amendment froze the inventory method, current baseline, four execution
classes, convergence rules, and implementation order. Its implementation then
activated two controlled READ waves and one governed WRITE through immutable
signed releases. The final installed runtime contains eleven capabilities and
preserves the existing process topology.

## 2. Authority and Precedence

- EOS remains the authoritative owner of Project, approval-policy, accounting,
  Budget, SpendExecution, VoucherCandidate, Journal, allocation, and P&L state.
- OA remains the identity, organization, Role/Group, effective authorization,
  active-principal, and service-trust decision SoR.
- WC remains the coordination SoR for delegation, route, atomic claim, human
  decision, wait/resume delivery, ACK, and WorkResult delivery.
- AE owns IA/PA orchestration, semantic interpretation, planning, installed
  facade composition, Product Capability selection, RuntimeJob execution, and
  owner-facing projection.
- NSL owns the deterministic Skill contract and execution program. NSL does not
  own ERP business state or human approval state.
- W70-CA01 remains authoritative for canonical operation naming, Tool identity,
  Skill-Pack admission, and the distinction between inventory and activation.
- W70-CA02 remains authoritative for installed multi-Skill composition.
- W80-CA00U remains authoritative for fixture prohibition and installed
  product evidence. CA00V adds operation-path reconciliation without weakening
  those rules.
- The exact signed release, Product Capability Registry, runtime admission lock,
  and activation lock are the operational truth when an older source inventory
  still labels an operation `CANDIDATE`.

## 3. Non-Negotiable Architecture

### 3.1 Canonical terminology

The normative term in CA00V is:

> **Canonical Owner-Service Operation Contract and Handler**

It has two inseparable parts:

1. a typed operation contract containing operation identity, input/output
   schema, OA action, business preconditions, idempotency, evidence,
   verification, replay, and reconciliation semantics; and
2. the application-service handler implemented inside the service that owns
   the authoritative state and database transaction.

For EOS-owned Project and accounting operations, the handler is implemented
inside the existing EOS API service and transaction boundary. AE contains only
the protected facade client, NSL operation adapter, capability selection, and
cross-operation orchestration. Shared contract artifacts may live under
`contracts/` and MyBee Tool/Skill registries, but EOS business rules must not be
moved into AE or a shared runtime library.

`Product Operation` is permitted only as shorthand for this term. It never
means a standalone service, daemon, deployment image, process, or queue.

### 3.2 Converged operation model

```text
Menu-driven path
  Web -> protected AE facade -> existing owner-service API
      -> Canonical Owner-Service Operation Handler

Agent-driven path
  IA -> WorkIntent/Context -> AgentPlan -> admitted NSL Skill
     -> AE operation adapter -> the same existing owner-service API
     -> the same Canonical Owner-Service Operation Handler

Approval-required path
  either entry -> WC wait/approval/claim -> generalized resume
               -> existing owner-service API
               -> the same Canonical Owner-Service Operation Handler
```

The two entry paths may have different interaction, confirmation, planning,
and presentation contracts. They must share the same typed operation contract,
OA action, business preconditions, idempotency semantics, evidence, replay
identity, and authoritative owner-service handler.

### 3.3 Existing process and queue reuse

CA00V assumes no new process, worker, daemon, queue, or deployment image. The
implementation must reuse:

- the existing AE Agent Runtime worker and RuntimeJob queue;
- the existing WC assignment, event-delivery, approval, claim, and resume
  workers and stores;
- the existing EOS API process and owner-service transaction boundary; and
- the existing owner-service outbox publisher and delivery contracts.

This reconciliation changes call convergence and contract ownership, not the
installed process topology. A separate worker or process may be proposed only
when an independent asynchronous lifecycle is demonstrated by long-running
execution, lease/heartbeat ownership, independent scaling, crash recovery, or
bounded retry requirements. Such a change requires a separate controlled
decision, topology/OCI/Compose update, readiness contract, and protected Gate;
it is not authorized by CA00V.

### 3.4 What CA00V does not do

CA00V does not:

- route ordinary browser traffic through the NSL compiler or runtime;
- create one large Skill for an end-to-end business journey;
- move ERP validation or mutation into AE, WC, or the browser;
- use WC as a generic command queue for EOS;
- activate every persisted CRUD action as an Agent capability;
- expose internal service APIs directly to the model;
- add a Product Operation process, worker, daemon, queue, or image;
- duplicate an existing AE Runtime, WC, EOS API, or outbox lifecycle;
- admit a Skill without exact source, schema, digest, signature, trust, OA,
  replay, verification, and rollback evidence; or
- use a scenario, fixed Tenant, fixed Project, fixed amount, or fixture to fill
  an operation-contract gap.

## 4. Source-Backed Baseline

### 4.1 User-facing Web surfaces

The installed AE Web router currently exposes these protected feature groups:

| Surface | Representative functions | Current primary owner path |
| --- | --- | --- |
| Workspace | Chat, Agent progress, business result | AE Agent Runtime, CX/MO, Product Runtime |
| Project | my Projects, applications, Budget | AE facade -> EOS; approval via WC |
| Electronic approval | proposal, generic documents, inbox | AE facade -> EOS; decision via WC |
| Accounting | voucher review, attachments, posting result | AE facade and active NSL WRITE -> EOS |
| Content | upload, documents, retrieval | AE -> CX/private object storage |
| Artifact | render, preview, download | AE/CX artifact runtime |
| Operations | service state and diagnostics | AE/AG/MO/CX projections |
| Administration | Platform and Tenant administration | AE facade -> OA/EOS/AG |

Source authorities include `apps/nex-ae-web/src/app/router/AppRouter.tsx`, the
feature pages under `apps/nex-ae-web/src/features`, and the route registration
in `services/nex-ae-api/nex_ae_api/main.py`.

### 4.2 Current Tool and NSL truth

The repository contains 18 canonical Tool entries in
`domains/mybee/skills/tool_inventory.v1.json`. The descriptor inventory is not
the installed activation authority. The current operational truth is:

- runtime profile: `VERIFIED_PRODUCT_RELEASE`;
- activation state: `ACTIVE_GENERALIZED`;
- active admission:
  `deployment/locks/ae-mybee-m1-runtime-admission.v6.json`;
- active registry:
  `deployment/environments/ae-product-capability-registry.mybee-m1.v6.json`;
- active activation decision:
  `deployment/locks/ae-mybee-m1-runtime-activation.v6.json`; and
- active runtime-selectable capabilities: exactly four.

| Active capability | NSL source | Semantics | OA action |
| --- | --- | --- | --- |
| `FINANCE.COST_ALLOCATION.RUN` | `d04_accounting/allocation_execution.v1.ns` | WRITE | `finance:allocation:execute` |
| `FINANCE.PROJECT_PNL.RECONCILE` | `d04_accounting/project_pnl_reconcile.v1.ns` | READ in current lock | `project:pnl:read` |
| `FINANCE.VOUCHER.APPROVE_AND_POST` | `d04_accounting/journal_posting.v1_0_2.ns` | WRITE | `finance:journal:approve` |
| `PROJECT.WORK_CODE_SET.GET` | `d12_project/work_code_context.v1.ns` | READ | `project:work-code:read` |

`FINANCE.PROJECT_PNL.RECONCILE` refreshes a durable projection while the active
registry classifies it as READ. CA00V does not silently change that contract.
Its mutation and replay semantics must be explicitly reconciled before the next
release. The valid outcomes are either a proven idempotent projection READ
profile or reclassification as a governed materialization command.

### 4.3 AE facade and WC topology

The following source-backed facts are frozen:

- `business_proposal_facade.py`, `project_application_facade.py`,
  `project_budget_facade.py`, `electronic_approval_facade.py`,
  `business_voucher_facade.py`, `spend_execution_facade.py`, and
  `project_facade.py` expose protected Web-facing AE facades and call EOS.
- `approval_facade.py` calls WC for approval-gate list/detail, role-pool claim,
  and decision, and calls EOS for authoritative accounting presentation where
  needed.
- WC `work_item_api.py`, `coordination_api.py`, `approval_api.py`, and
  `work_result_api.py` own work creation, route, claim, human decision, and
  result delivery. They do not own Project or accounting mutation.
- `nsl_step_executions.py` and `agent_runtime_dispatcher.py` admit only exact
  planned `LOCAL_SKILL` execution with the bound backend, Skill identity,
  semantic hash, runtime contract, and trust policy.
- No additional Product Operation process is present or required. The desired
  convergence point is the existing owner-service application handler behind
  its existing API.

## 5. Inventory Method and Legend

Every user-visible feature and Agent-selectable business capability is audited
against the following columns:

| Column | Required interpretation |
| --- | --- |
| Web/API | installed Web surface and protected public or internal API exist |
| AE direct facade | AE calls the owner service without NSL execution |
| WC purpose | `NONE`, `DELEGATION`, `APPROVAL`, `CLAIM`, `DELIVERY`, or `RESUME` |
| Canonical operation ID | existing admitted ID, proposed ID, or `N/A` for non-ERP platform interaction |
| NSL source | executable `.ns` source exists, descriptor only, or absent |
| Admission/runtime | `ACTIVE`, `CANDIDATE`, `DEFERRED`, `COMPATIBILITY`, or `N/A` |
| OA action | effective user or service authority required at execution time |
| Reliability | query hash/result hash or idempotency/payload hash/evidence/verification/reconciliation contract |
| Class | one of `A_API`, `B_NSL_READ`, `C_NSL_WRITE`, `D_WC` |

`PROPOSED` operation IDs are planning identities only. They are not runtime
configuration and cannot enter a prompt, registry, manifest, or activation lock
until their source-backed contract Slice is complete.

## 6. Class A: API-Only by Design

Class A operations remain protected product APIs. They may use a Canonical
Owner-Service Command or Query Handler, but they are not selected as NSL Skills.

| Feature family | Web/API | AE facade | WC purpose | Canonical operation | OA / reliability | Decision |
| --- | --- | --- | --- | --- | --- | --- |
| Login, logout, session recovery | yes | AE/OA session client | none | `N/A_AUTH_SESSION` | OA session authority and revocation | API only |
| Platform Tenant administration | yes | administration facade | none | `N/A_PLATFORM_ADMIN` | `platform:tenant:admin`; command replay required | API only |
| Tenant user lifecycle | yes | administration facade | none | `N/A_IDENTITY_ADMIN` | `tenant:identity:admin`; suspend, never hard-delete | API only |
| Role, Group, grant administration | yes | administration facade | none | `N/A_AUTHORIZATION_ADMIN` | `tenant:authorization:admin`; session invalidation | API only |
| Organization and leadership administration | yes | administration facade -> EOS/OA | none | `N/A_ORGANIZATION_ADMIN` | `tenant:organization:admin`; revision-safe commands | API only |
| Login/audit history | yes | administration facade | none | `N/A_AUDIT_QUERY` | `tenant:audit:read`; owner-safe projection | API only |
| Tenant-safe operations projection | yes | administration facade -> AG/MO/CX | none | `N/A_OPERATIONS_QUERY` | `tenant:operations:observe`; redacted | API only |
| Upload, document list, retrieval | yes | AE -> CX/object storage | none | `N/A_CONTENT_API` | owner/tenant scope; object hash and retention | API only |
| Artifact preview/download | yes | AE artifact runtime | none | `N/A_ARTIFACT_API` | owner scope; object digest and access audit | API only |
| Project application draft/edit/attachment | yes | project application facade -> EOS | approval only after submit | proposed `PROJECT.APPLICATION.DRAFT_*` | request hash, immutable submitted revision | API only |
| Project Budget request draft/revision | yes | project budget facade -> EOS | approval after explicit request | proposed `FINANCE.PROJECT_BUDGET.DRAFT_*` | revision hash and command replay | API only |
| Proposal and generic-document draft/edit | yes | proposal/electronic-approval facade -> EOS | approval after submit | proposed `APPROVAL.DOCUMENT.DRAFT_*` | immutable submitted revision | API only |
| Spend evidence upload/review | yes | spend facade and attachment API -> EOS/RustFS | resume after explicit review | proposed `FINANCE.SPEND_EVIDENCE.REVIEW` | object/evidence hash and replay | API only |
| VoucherCandidate user review/revision | yes | business voucher facade -> EOS | accounting approval after submit | proposed `FINANCE.VOUCHER_CANDIDATE.REVISE` | immutable revision/evidence-set hash | API only |
| Account, document, money, and Project selectors | yes | AE facade -> EOS | none | `N/A_UI_REFERENCE_QUERY` | fresh authority, owner-safe projection | API only |

The `DRAFT_*` planning identities do not authorize hidden automatic submission.
An Agent may propose draft content through an admitted typed activation policy,
but explicit user review and submit remain separate product boundaries.

## 7. Class B: NSL READ Activation Targets

Class B contains side-effect-free queries or explicitly admitted deterministic
projection reads that may be selected from natural language. Menu queries stay
on the direct API path and reuse the same owner-service query handler.

### 7.1 Existing inventory and runtime status

| Canonical operation | Web/API / AE direct | WC purpose | NSL source | Admission/runtime | OA action | Reliability decision |
| --- | --- | --- | --- | --- | --- | --- |
| `PROJECT.WORK_CODE_SET.GET` | EOS API; runtime consumer | none | yes | `ACTIVE` | `project:work-code:read` | query and result hash |
| `FINANCE.PROJECT_PNL.RECONCILE` | Workspace result; runtime consumer | delegation/result delivery | yes | `ACTIVE` | `project:pnl:read` | exact replay; semantics reclassification audit required |
| `FINANCE.COST_ALLOCATION.VERIFY` | EOS API; no dedicated Web action | none | absent | `CANDIDATE` | `finance:allocation:verify` | query hash and result hash required |
| `FINANCE.FX_RATE.HISTORY` | EOS API; no active Agent path | none | absent | `CANDIDATE` | `finance:fx:read` | response schema missing; result hash required |
| `FINANCE.FX_RATE.RESOLVE` | EOS API; used inside accounting | none | absent | `CANDIDATE` | `finance:fx:read` | response schema missing; result hash required |
| `FINANCE.PROJECT_PNL.GET` | EOS API and Project projection | none | absent | `CANDIDATE` | `project:pnl:read` | fully typed query/result hash |
| `FINANCE.VOUCHER_CANDIDATE.GET_V2` | EOS API and voucher facade | none | absent | `DEFERRED` | service trust only in v1 | user authority decision required before activation |
| `FINANCE.VOUCHER_CANDIDATE.VALIDATE` | EOS API and voucher workflow | none | absent | `CANDIDATE` | service trust only in v1 | typed result hash; user authority decision required |
| `FINANCE.VOUCHER_POSTING.ADMIT` | EOS pre-post admission | none | absent | `CANDIDATE` | `finance:journal:approve` | immutable approval/evidence binding |
| `PROJECT.BUSINESS_READINESS.GET` | EOS API and Project workflow | none | absent | `CANDIDATE` | `project:work-code:read` | typed query/result hash |
| `PROJECT.WORK_ASSIGNMENT.LIST` | EOS API | none | absent | `CANDIDATE` | `project:work-assignment:read` | typed query/result hash |

### 7.2 Missing canonical READ candidates

The following user functions have direct product APIs but no admitted Tool in
the current 18-operation inventory. Their final operation IDs are deliberately
not frozen until source/API/schema reconciliation:

- active Project list and Project detail by Project Code;
- Project application status and immutable revision history;
- Business Proposal and electronic-approval status;
- SpendExecution and evidence status;
- Project Budget authority, availability, commitment, and execution summary;
- approved Account catalog and posting-rule explanation; and
- PostedJournal and Project expense lineage lookup.

These are `B_NSL_READ_CANDIDATE` only when a supported natural-language use
case exists. A menu list endpoint alone is not sufficient reason to create a
Skill.

## 8. Class C: NSL Governed WRITE Activation Targets

Class C operations change authoritative ERP state. They require exact typed
input, fresh OA authority, idempotency, payload hash, evidence, verification,
UNKNOWN outcome reconciliation, replay, rollback, and protected PostgreSQL
acceptance before activation.

### 8.1 Existing inventory and runtime status

| Canonical operation | Web/API / AE direct | WC purpose | NSL source | Admission/runtime | OA action | Reliability decision |
| --- | --- | --- | --- | --- | --- | --- |
| `FINANCE.COST_ALLOCATION.RUN` | Agent product path; EOS API | result delivery | yes | `ACTIVE` | `finance:allocation:execute` | payload hash, idempotency, verification, reconciliation |
| `FINANCE.VOUCHER.APPROVE_AND_POST` | voucher journey and Agent path | accounting approval and resume | yes | `ACTIVE` | `finance:journal:approve` | immutable proof, exactly-once post, UNKNOWN reconcile |
| `FINANCE.COST_ALLOCATION_PLAN.RELEASE` | EOS API | BUSINESS_FORMAL | absent | `CANDIDATE` | `finance:cost-allocation-plan:approve` | success schema missing; full WRITE gate required |
| `FINANCE.FX_RATE.IMPORT` | EOS API | none | absent | `CANDIDATE` | `finance:fx:publish` | success schema missing; source lineage and replay required |
| `FINANCE.VOUCHER_CANDIDATE.CREATE_V2` | voucher facade/EOS workflow | none before submit | absent | `CANDIDATE` | `finance:voucher-candidate:create` | typed payload hash, idempotency, verification |
| `FINANCE.VOUCHER_DRAFT.CREATE` | compatibility path | NSL WRITE approval in legacy path | historical/compatibility | `ACTIVE_COMPATIBILITY` in inventory only, not current v6 runtime | `finance:voucher-draft:create` | retirement/alias decision required |
| `PROJECT.WORK_ASSIGNMENT.ASSIGN` | EOS API | BUSINESS_FORMAL | absent | `CANDIDATE` | `project:work-assignment:manage` | success schema missing; payload hash and verification |
| `PROJECT.WORK_CODE_SET.APPROVE` | EOS API | BUSINESS_FORMAL | absent | `CANDIDATE` | `project:work-code:approve` | success schema missing; evidence and replay required |

### 8.2 Missing governed WRITE candidates

The following installed product mutations require Canonical Owner-Service
Operation Contract and Handler reconciliation before any NSL activation
decision:

- Project application explicit submit and approved lifecycle transition;
- Project initial Budget activation and later Budget amendment/transfer;
- Business Proposal explicit submit;
- SpendExecution record/finalize after approved proposal;
- VoucherCandidate explicit accounting submit; and
- controlled account-correction resubmission.

These operations are not automatically admitted. The first implementation
Slice must decide whether natural-language execution is allowed, whether
explicit user confirmation is mandatory, and which human approval or consent
wait precedes the terminal ERP side effect. Draft editing remains Class A.

## 9. Class D: WC Coordination Only

Class D is not an NSL Skill family. It may be entered by an Agent plan or an
API command, but WC owns coordination state and never substitutes for the
Canonical Owner-Service Operation Handler.

| Coordination family | Web/API | AE facade | Canonical operation ID | OA action | Reliability contract |
| --- | --- | --- | --- | --- | --- |
| IA to PA/CA/EA delegation | internal API | delegated-work/runtime facade | `N/A_WC_DELEGATION` | `work:delegate`, `work:claim` as applicable | delegation hash, atomic claim, replay |
| Project committee approval | approval inbox | approval facade -> WC | `N/A_WC_APPROVAL` | fresh committee authority | immutable case/revision, ordered decisions |
| Proposal APPROVAL/CONSENT | approval inbox | approval facade -> WC | `N/A_WC_APPROVAL` | fresh position/role authority and SoD | immutable line hash, claim, decision replay |
| REFERENCE delivery | inbox/notification projection | approval facade -> WC | `N/A_WC_REFERENCE` | recipient visibility only | outbox/inbox, ACK loss, non-blocking replay |
| Accounting direct/role-pool approval | approval inbox | approval facade -> WC | `N/A_WC_ACCOUNTING_APPROVAL` | `finance_approver` and SoD | atomic first claim, no reassignment, replay |
| Generalized wait and resume | progress/workspace | runtime event APIs | `N/A_WC_RESUME` | bound Product authority | typed event, wait satisfaction, dedup resume |
| WorkResult delivery | Workspace result | WC event delivery -> AE | `N/A_WC_RESULT_DELIVERY` | owner/tenant visibility | outbox/inbox ACK, idempotent publication |

## 10. Gap and Drift Register

| ID | Finding | Risk | Required closure |
| --- | --- | --- | --- |
| `V-G01` | 18-operation descriptor inventory and four-operation active release differ | inventory may be mistaken for activation | publish one generated status matrix from exact locks |
| `V-G02` | many installed user functions lack canonical Tool identity | Agent and menu semantics can diverge | operation-by-operation product contract audit |
| `V-G03` | `PROJECT_PNL.RECONCILE` is active as READ while refreshing durable projection | hidden mutation under READ policy | explicit semantics decision and replay proof |
| `V-G04` | `VOUCHER_DRAFT.CREATE` remains compatibility vocabulary | old and current accounting identities may coexist | alias/retirement decision and active-import audit |
| `V-G05` | several candidate tools have status-only responses | model/runtime cannot verify deterministic outcome | canonical success schema before NSL source |
| `V-G06` | some READ candidates use service-trust-only OA action | owner-facing Agent READ may bypass user authority | fresh user-and-service authorization contract |
| `V-G07` | direct AE facade and NSL adapter may call different handler layers | duplicate validation and replay behavior | one Canonical Owner-Service Operation Handler per operation |
| `V-G08` | UI CRUD could be over-promoted to Skills | unnecessary latency and runtime complexity | Class A guard and activation review checklist |
| `V-G09` | WC may appear to be an ERP execution path | coordination and business mutation ownership blur | Class D topology tests and documentation |
| `V-G10` | operation coverage can be expanded using scenario-specific adapters | fixture residue and brittle activation | generic registry, signed pack, variation and residue gates |

## 11. Activation Priority

### Wave 1: Registry and semantics reconciliation

1. Generate a source-backed operation matrix from Tool inventory, EOS contracts,
   AE facades, Skill sources, signed bundle, registry, admission, and activation.
2. Resolve `PROJECT_PNL.RECONCILE` semantics.
3. Freeze the `VOUCHER_DRAFT.CREATE` compatibility retirement decision.
4. Prove each active operation reaches one Canonical EOS Operation Handler
   through the existing EOS API process.
5. Add drift guards so candidate descriptors cannot be reported as active.

### Wave 2: Low-risk NSL READ expansion

Recommended order:

1. `FINANCE.PROJECT_PNL.GET`
2. `PROJECT.BUSINESS_READINESS.GET`
3. `PROJECT.WORK_ASSIGNMENT.LIST`
4. `FINANCE.COST_ALLOCATION.VERIFY`
5. `FINANCE.FX_RATE.RESOLVE`
6. `FINANCE.FX_RATE.HISTORY`

`VOUCHER_CANDIDATE.GET_V2`, `VALIDATE`, and `VOUCHER_POSTING.ADMIT` follow only
after user-authority and privacy decisions are complete.

### Wave 3: Governed WRITE expansion

Recommended order:

1. `FINANCE.VOUCHER_CANDIDATE.CREATE_V2`
2. `PROJECT.WORK_ASSIGNMENT.ASSIGN`
3. `PROJECT.WORK_CODE_SET.APPROVE`
4. `FINANCE.COST_ALLOCATION_PLAN.RELEASE`
5. `FINANCE.FX_RATE.IMPORT`

Every WRITE is activated separately. A passing compile or signed bundle is not
sufficient evidence for runtime activation.

### Wave 4: Missing product-operation decisions

Project submit, initial Budget activation, Proposal submit, SpendExecution,
Voucher submit, and Budget amendment require explicit-confirmation and human-
approval policy decisions before Skill authoring. No operation in this wave may
be inferred merely from an existing HTTP endpoint.

## 12. Proposed Implementation Slices

| Slice | Purpose | Exit gate |
| --- | --- | --- |
| `W80-CA00V.1` | executable operation inventory and exact activation truth | generated matrix, drift test, no runtime change |
| `W80-CA00V.2` | Canonical Owner-Service Operation Handler and facade convergence audit | active four operations share one in-service business handler each; no new process/queue |
| `W80-CA00V.3` | API-only, WC-only, and process-topology boundary guards | no UI CRUD Skill promotion; existing worker/API/outbox reuse proof |
| `W80-CA00V.4` | first READ activation wave | typed schemas, `.ns`, signed pack, registry, PostgreSQL gate |
| `W80-CA00V.5` | remaining READ and authority/privacy reconciliation | user/service OA, result hashes, cross-Tenant denial |
| `W80-CA00V.6` | first governed WRITE activation wave | idempotency, evidence, verification, UNKNOWN reconciliation |
| `W80-CA00V.7` | menu/Agent semantic equivalence acceptance | same owner result and lineage from both entry paths |
| `W80-CA00V.8` | installed protected closure and As-Built freeze | restart/replay, residue, Full Gate, rollback receipt |

Slice `.1` must be completed before choosing the exact operations in `.4` and
`.6`. If the generated source inventory differs from this document, source
truth wins and the discrepancy is recorded as a controlled delta rather than
being silently edited into a test fixture.

## 13. Acceptance Contract

CA00V is closed only when all of the following are true:

1. every installed user-facing feature family has one inventory row;
2. every existing canonical Tool has an exact current status derived from the
   signed release, registry, admission, and activation locks;
3. each feature is classified as API-only, NSL READ, NSL governed WRITE, or WC
   coordination-only;
4. each NSL operation has one Canonical Owner-Service Operation Handler inside
   the authoritative owner service and shared with the direct API path;
5. every READ has fresh OA, query hash, result hash, privacy, and cross-Tenant
   denial evidence;
6. every WRITE has fresh OA, payload hash, idempotency, evidence, verification,
   UNKNOWN reconciliation, replay, restart, and rollback evidence;
7. every approval-required operation uses WC only for coordination and resumes
   into the Canonical Owner-Service Operation Handler through the existing
   owner-service API;
8. menu and Agent execution produce semantically equivalent authoritative
   results without requiring identical interaction steps;
9. no product source contains Tenant-, Project-, amount-, ratio-, actor-, or
   scenario-specific fallback;
10. no new process, worker, queue, daemon, or image has been introduced unless
    a separate asynchronous-lifecycle decision and protected topology Gate were
    approved;
11. candidate, deferred, compatibility, admitted, and active states cannot be
    confused in runtime readiness or operator evidence; and
12. actual PostgreSQL, signed trust, Compose, Playwright where user-visible,
    Repository Full Gate, restart/replay, and zero-residue evidence pass.

## 14. Current Decision

W80-CA00V is closed as an installed As-Built baseline. The source-generated
inventory remains the authority for activation decisions, and a Tool remains
inactive unless its exact signed release, registry, admission, and activation
locks agree.

W80-CA00V.4 and W80-CA00V.5 promoted both planned READ waves through the
existing AE Runtime and EOS owner handlers. W80-CA00V.6 separately admitted
`FINANCE.VOUCHER_CANDIDATE.CREATE_V2` as the first new governed WRITE only
after its idempotency, payload-hash, evidence, verification, UNKNOWN outcome,
replay, restart, and rollback contracts passed. W80-CA00V.7 proved that its
menu/API and Agent/NSL entry paths converge on the same EOS operation and
authoritative result.

The final v9 registry exposes exactly eleven runtime-selectable capabilities.
W80-CA00V.8 proved the signed release in a non-root AE product image, the
canonical 18-service/21-process Compose topology, actual EOS PostgreSQL
restart/replay behavior, zero Slice residue, and exact-head Repository Full
Gate coverage. No new service, process, worker, queue, daemon, image type,
database table, or migration was introduced by CA00V. Detailed closure evidence
is recorded in
`docs/slices/mybee_phase1_w80_ca00v8_installed_protected_closure.md`.
