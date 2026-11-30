# NeX MyBee W80-CA00J Electronic Approval Document Catalog, Traditional Draft Entry, and Multi-Currency Presentation Boundary v1.0

**Status:** IMPLEMENTED / PROTECTED ACCEPTANCE CLOSED

**Predecessor:** W80-CA00I

**Boundary:** 46-type document inventory -> versioned catalog and activation ->
traditional draft entry -> amount/non-financial persistence separation -> shared
five-currency presentation -> PostgreSQL/Playwright/Repository acceptance

**Database migration:** Expected for the versioned catalog and the non-financial
electronic-approval aggregate, subject to the W80-CA00J.3 storage-fit audit.
The existing amount-bearing `BusinessProposal`, Project application,
`ApprovedDocumentEnvelope`, VoucherCandidate, Journal, and approval tables must
not be weakened, overloaded, or rewritten to avoid an additive migration.

## 1. Purpose

W80-CA00G and W80-CA00H established a durable amount-bearing business proposal,
human review, amount-tiered approval, VoucherCandidate review, and accounting
presentation. The installed Web, however, still assumes that a proposal begins
from an IA prompt or an already-created draft. It has no ordinary groupware
entry point where a user selects a document type and writes a new draft.

The requested catalog also contains leave, attendance, certificates, seals,
reports, access cards, IT changes, and other documents that do not carry a
positive monetary amount. The current EOS `BusinessProposal` contract requires
`requested_amount > 0`. Making that field nullable, inventing a zero amount, or
storing arbitrary form payloads in the amount-bearing aggregate would destroy a
useful domain invariant and blur accounting authority.

This amendment therefore freezes the following primary decision:

> A non-financial document must not be forced into the amount-bearing
> `BusinessProposal` aggregate. Catalog identity, review workflow, and approval
> infrastructure may be shared, but persistence and domain validation follow
> the document class.

The amendment also introduces a traditional menu-driven draft path while
preserving IA-assisted creation as an equal entry mode, and establishes one
currency presentation contract for proposals and vouchers.

## 2. Source-Backed Current State

### 2.1 Reusable foundations

The repository already provides:

- EOS-owned durable `BusinessProposal` drafts and immutable revisions;
- an EOS amount contract backed by `Numeric(20,4)` and a positive-amount check;
- Project application, approval, activation, and Project Code lifecycles;
- WC `BUSINESS_FORMAL` approval cases, stages, decisions, and rejection reasons;
- AE protected facades and an authenticated proposal list/review/revision UI;
- an AE Web business-proposal client that already exposes a create command;
- owner-scoped IA Workspace and progress/result projection;
- effective account catalogs, VoucherCandidate review, and immutable posting;
- authenticated navigation for proposal, approval, document, and operational
  views.

These foundations are reused. No parallel approval engine, queue, runtime, or
browser-side authority model is admitted.

### 2.2 Confirmed gaps

The current source does not yet provide:

- a server-owned, versioned electronic-approval document catalog;
- a traditional `new document` selector and form-rendering route;
- a persistence aggregate for non-financial approval documents;
- a formal activation policy separating catalog presence from product support;
- one shared money input and formatter across proposal, approval, Workspace,
  and voucher surfaces;
- consistent fraction-digit and alignment behavior for KRW, USD, JPY, CNY,
  and VND.

Current Web money formatting is locally implemented and differs by surface.
JavaScript floating-point conversion is also not an acceptable canonical value
boundary for accounting input.

## 3. Canonical Ownership and Aggregate Classes

| Class | Canonical aggregate | Owner | Admission rule |
| --- | --- | --- | --- |
| `AMOUNT_PROPOSAL` | Existing `BusinessProposal` | EOS | A positive amount and currency are mandatory |
| `PROJECT_APPLICATION` | Existing Project application/lifecycle | EOS | Approval creates or changes Project authority; Project rules dominate amount presentation |
| `NON_FINANCIAL_APPROVAL` | New `ElectronicApprovalDocument` shell and immutable revision | EOS until a dedicated domain SoR is admitted | No fabricated monetary amount; typed form schema and approval policy are mandatory |
| `DOMAIN_REPORT` | `ElectronicApprovalDocument` approval shell plus a domain record/reference when admitted | EOS shell and catalog-declared domain owner | Approval history is not a substitute for the resulting report/registration SoR |

`ElectronicApprovalDocument` is distinct from the existing
`ApprovedDocumentEnvelope`. The former is an editable pre-submission document
and immutable revision lineage. The latter remains the approved authority
envelope used by downstream controlled execution.

EOS owns the catalog and cross-domain approval shell because no HR, Legal,
Travel, Procurement, Security, or IT domain service currently owns these
records. Each catalog definition must nevertheless declare `record_owner` and
`post_approval_effect`. A future domain service may assume that record without
changing the stable document type code or historical approval lineage.

## 4. Forty-Six-Type Compatibility Inventory

The following table is an admission inventory, not an activation list.
Canonical operation names follow `<DOMAIN>.<BUSINESS_OBJECT>.<ACTION>`. The
final form schema, owner, and approval policy must pass owner review before an
entry becomes `ACTIVE`.

| No. | Candidate operation identity | User-facing type | Class | Current-contract decision |
| ---: | --- | --- | --- | --- |
| 1 | `HR.LEAVE.REQUEST` | 휴가신청서 | `NON_FINANCIAL_APPROVAL` | New typed non-financial form |
| 2 | `PROJECT.EXPENSE.PROPOSE` | 경비 프로젝트 품의서 | `PROJECT_APPLICATION` | Reuse Project application; optional budget fields do not make it a generic proposal |
| 3 | `GENERAL.MEMO.PROPOSE` | 기안서 | `NON_FINANCIAL_APPROVAL` | New general typed memo form |
| 4 | `PROJECT.SALES.PROPOSE` | 영업 프로젝트 품의서 | `PROJECT_APPLICATION` | Reuse Project application with purpose type |
| 5 | `HR.ATTENDANCE.ADJUST` | 근태신청서 | `NON_FINANCIAL_APPROVAL` | New typed attendance form |
| 6 | `FINANCE.PERSONAL_EXPENSE.CLAIM` | 지출결의서(개인경비) | `AMOUNT_PROPOSAL` | Reuse amount proposal and downstream voucher review |
| 7 | `HR.DIRECT_ATTENDANCE.REQUEST` | 직근신청서 | `NON_FINANCIAL_APPROVAL` | Meaning and owner require HR review before activation |
| 8 | `LEGAL.SEAL.IMPRINT_REQUEST` | 인장 날인 신청 | `NON_FINANCIAL_APPROVAL` | New typed legal form |
| 9 | `LEGAL.SEALED_DOCUMENT.REGISTER` | 날인문서 등록 | `DOMAIN_REPORT` | Approval shell plus immutable legal registration record |
| 10 | `PROCUREMENT.MATERIAL_PURCHASE.PROPOSE` | 원자재/상품 구매품의서 | `AMOUNT_PROPOSAL` | Reuse amount proposal; procurement execution remains separate |
| 11 | `SALES.COUNTERPARTY.REGISTER` | 거래처등록 신청서 | `DOMAIN_REPORT` | Approval shell; approved master-data creation requires a future domain owner |
| 12 | `TRAVEL.DOMESTIC.REQUEST` | 국내 출장신청서 | `NON_FINANCIAL_APPROVAL` | New typed travel request; estimated amount may be optional metadata |
| 13 | `TRAVEL.DOMESTIC.SETTLE` | 국내 출장보고서 및 정산서 | `AMOUNT_PROPOSAL` | Expense settlement uses amount proposal; report attachment/reference is preserved |
| 14 | `PROJECT.GOVERNMENT.PROPOSE` | 정부과제 프로젝트 품의서 | `PROJECT_APPLICATION` | Reuse Project application with purpose type |
| 15 | `FINANCE.CORPORATE_CARD.LIMIT_REQUEST` | 카드증액(사용)신청서 | `AMOUNT_PROPOSAL` | Requested limit is the governed amount |
| 16 | `FINANCE.FUND_EXECUTION.PROPOSE` | 자금 집행품의서 | `AMOUNT_PROPOSAL` | Reuse amount proposal |
| 17 | `HR.CERTIFICATE.REQUEST` | 신청서-증명서 | `NON_FINANCIAL_APPROVAL` | New typed certificate request |
| 18 | `HR.CONGRATULATORY_LEAVE.REQUEST` | 경조휴가신청서 | `NON_FINANCIAL_APPROVAL` | New typed leave form |
| 19 | `FINANCE.CARD_EXPENSE.CLAIM` | 지출결의서(카드) | `AMOUNT_PROPOSAL` | Reuse amount proposal and voucher review |
| 20 | `PROJECT.DEVELOPMENT.PROPOSE` | 개발 프로젝트 품의서 | `PROJECT_APPLICATION` | Reuse Project application with purpose type |
| 21 | `LEGAL.GUARANTEE_INSURANCE.REQUEST` | 보증보험 신청서 | `NON_FINANCIAL_APPROVAL` | Guarantee amount may be typed metadata; owner review decides whether an amount proposal is also required |
| 22 | `GENERAL.COUNTERPARTY_COURTESY.REQUEST` | 거래처 경조금&경조화환 신청서 | `AMOUNT_PROPOSAL` | Reuse amount proposal |
| 23 | `FINANCE.OVERTIME_MEAL.CLAIM` | 지출결의서(야근휴일식대) | `AMOUNT_PROPOSAL` | Reuse amount proposal and voucher review |
| 24 | `TRAVEL.OVERSEAS.REQUEST` | 해외 출장신청서 | `NON_FINANCIAL_APPROVAL` | New typed request; multi-currency estimates remain display metadata until admitted |
| 25 | `TRAVEL.OVERSEAS.REPORT` | 해외 출장보고서 | `DOMAIN_REPORT` | Approval shell plus travel report record/reference |
| 26 | `GENERAL.BUSINESS_CARD.REQUEST` | 신청서-명함 | `NON_FINANCIAL_APPROVAL` | New typed request |
| 27 | `HR.FLEXIBLE_SCHEDULE.REQUEST` | 시차출퇴근제 | `NON_FINANCIAL_APPROVAL` | New typed schedule request |
| 28 | `HR.RESIGNATION.SUBMIT` | 퇴직원 | `NON_FINANCIAL_APPROVAL` | New typed HR form with restricted visibility |
| 29 | `GENERAL.COOPERATION.REQUEST` | 업무협조요청서 | `NON_FINANCIAL_APPROVAL` | New typed cooperation request |
| 30 | `HR.WORKFORCE_HIRING.REQUEST` | 인력계획서/충원요청서 | `NON_FINANCIAL_APPROVAL` | Headcount and position are primary; budget fields are optional metadata |
| 31 | `WELFARE.CONDO.REQUEST` | 콘도이용신청서 | `NON_FINANCIAL_APPROVAL` | New typed welfare form |
| 32 | `PROJECT.PROPOSAL.PROPOSE` | 제안 프로젝트 품의서 | `PROJECT_APPLICATION` | Reuse Project application with purpose type |
| 33 | `LEGAL.CORPORATE_DOCUMENT.REQUEST` | 법인서류 발급신청서 | `NON_FINANCIAL_APPROVAL` | New typed legal request |
| 34 | `PROCUREMENT.PURCHASE_PRICE.PROPOSE` | 구매단가 품의서 | `AMOUNT_PROPOSAL` | Reuse amount proposal; line-price schema is catalog controlled |
| 35 | `LEGAL.SEAL.CHECKOUT_REQUEST` | 인장 반출 신청 | `NON_FINANCIAL_APPROVAL` | New typed legal request |
| 36 | `CONTROL.INTERNAL_MEMO.PROPOSE` | 기안서(내부통제) | `NON_FINANCIAL_APPROVAL` | New restricted typed memo form |
| 37 | `SALES.COUNTERPARTY_EVALUATION.MANAGE` | 거래처 평가등록 및 관리 | `DOMAIN_REPORT` | Approval shell plus versioned evaluation record |
| 38 | `HR.NVT_INCENTIVE.REQUEST` | NVT인센티브 지급신청서 | `AMOUNT_PROPOSAL` | Reuse amount proposal; payroll privacy remains separate |
| 39 | `SECURITY.ACCESS_CARD.REQUEST` | 출입카드 발급신청서 | `NON_FINANCIAL_APPROVAL` | New typed security request |
| 40 | `IT.ERP_GROUPWARE.CHANGE_REQUEST` | ERP&그룹웨어 수정요청서 | `NON_FINANCIAL_APPROVAL` | New typed IT change request |
| 41 | `PROCUREMENT.PURCHASE_PLAN.PROPOSE` | 기간별 구매계획 품의서 | `AMOUNT_PROPOSAL` | Governed planned amount and period are mandatory |
| 42 | `MANUFACTURING.PRODUCTION_PLAN.PROPOSE` | 월 생산계획 품의서 | `DOMAIN_REPORT` | Approval shell plus versioned production-plan record |
| 43 | `HR.HOUSING_LOAN.REQUEST` | 주택 대여금 신청서 | `AMOUNT_PROPOSAL` | Requested principal is the governed amount |
| 44 | `FINANCE.COUNTERPARTY_EXPENSE.CLAIM` | 지출결의서(거래처) | `AMOUNT_PROPOSAL` | Reuse amount proposal and voucher review |
| 45 | `HR.MONTHLY_HIRING_PLAN.PROPOSE` | 인력충원계획서(월별) | `DOMAIN_REPORT` | Approval shell plus versioned workforce plan |
| 46 | `HR.SELF_DEVELOPMENT.REQUEST` | 자기계발비 신청서 | `AMOUNT_PROPOSAL` | Reuse amount proposal and voucher review |

The inventory freezes identity and preliminary routing only. Ambiguous Korean
business terms, privacy classification, retention, and post-approval side
effects require domain-owner review. In particular, entries 7, 12, 21, 24, 30,
36, 42, and 45 must not be activated from UI assumptions alone.

## 5. Versioned Document Catalog

### 5.1 Catalog identity

Each definition contains at least:

- stable `document_type_code` using the canonical operation identity;
- immutable `catalog_version` and `definition_version`;
- Korean display label, category, description, and sort order;
- aggregate class and `record_owner`;
- immutable `template_definition_json`, `template_digest`, and renderer
  compatibility version;
- amount policy: `REQUIRED`, `OPTIONAL_METADATA`, or `FORBIDDEN`;
- Project policy: `REQUIRED`, `OPTIONAL`, or `FORBIDDEN`;
- approval policy reference and permitted line-selection behavior;
- attachment policy and privacy classification;
- WorkCode/capability/OA action bindings where applicable;
- post-approval effect and downstream authority contract;
- effective interval, aliases, superseded version, and definition digest.

Historical drafts and approvals remain bound to the exact definition version
and digest admitted at creation. Editing a catalog row in place is forbidden.

### 5.2 Project attribution policy

Project attribution is a document-type policy, not a universal electronic-
approval requirement.

- `REQUIRED`: Project applications, Project-scoped expenditure proposals, and
  other explicitly Project-governed documents must carry an active authorized
  Project Code.
- `OPTIONAL`: a Project may be selected when the document genuinely concerns
  one, but absence is valid and must not be replaced with a personal default.
- `FORBIDDEN`: personal or company-wide documents such as ordinary leave,
  attendance, certificates, resignation, access-card, and similar requests do
  not accept Project attribution.

`ElectronicApprovalDocument.project_code` is therefore nullable. The protected
command validates its presence or absence against the exact catalog definition.
A browser, IA, or server must not invent a default Project merely to satisfy a
generic persistence shape. Internal Project UUIDs may be resolved only after an
admitted Project Code is supplied.

### 5.3 Minimal document template contract

Every admitted document definition, including amount proposals and Project
applications, carries a small versioned declarative template. The template is
stored with the immutable catalog definition rather than hardcoded per document
inside AE Web.

The expected catalog columns are:

- `template_definition_json`: a bounded declarative object containing the
  default title, editable-title policy, ordered field definitions, labels,
  supported control types, required flags, allowed values, and basic validation;
- `template_digest`: a domain-separated digest of the canonical template;
- `renderer_compatibility_version`: the minimum admitted renderer contract.

The template language permits only a fixed allowlist of ordinary controls such
as text, multiline text, date, date range, number, money, select, employee,
company, and Project selector. It cannot contain scripts, HTML, expressions,
remote URLs, database queries, executable validation, authority rules, or
approval logic.

An example logical definition is:

```json
{
  "template_kind": "FIELD_LIST",
  "title": {
    "default": "휴가신청서",
    "editable": true,
    "required": true
  },
  "fields": [
    {
      "key": "leave_type",
      "label": "휴가 구분",
      "control": "SELECT",
      "required": true,
      "options": ["ANNUAL", "HALF_DAY", "OTHER"]
    },
    {
      "key": "leave_period",
      "label": "휴가 기간",
      "control": "DATE_RANGE",
      "required": true
    },
    {
      "key": "reason",
      "label": "사유",
      "control": "MULTILINE_TEXT",
      "required": true
    }
  ]
}
```

The actual draft stores a required user-facing `title`, the validated typed
payload, and the exact catalog definition/template digest. The template is a
form and validation projection; authoritative amount, Project, employee,
approval, and domain rules remain server contracts. A template change appends a
new immutable definition version and never changes historical drafts in place.

### 5.4 Activation lifecycle

The lifecycle is:

```text
DESIGN_CANDIDATE -> REVIEWED -> ADMITTED_INACTIVE -> ACTIVE -> RETIRED
```

- `DESIGN_CANDIDATE`: named and classified, but not available to users.
- `REVIEWED`: domain, security, privacy, and retention decisions are complete.
- `ADMITTED_INACTIVE`: schema and code are deployable, but operations have not
  activated the type.
- `ACTIVE`: visible to authorized users during the effective interval.
- `RETIRED`: no new draft; historical drafts, approvals, and references remain
  readable under retention and authorization policy.

The initial 46 definitions enter as `DESIGN_CANDIDATE`. Existing product paths
may be promoted only after their exact mapping and protected acceptance pass.
Catalog presence alone never proves that a form is operational.

Activation is fail-closed when the renderer version, schema digest, aggregate
handler, approval policy, OA action, or downstream owner is missing or
incompatible.

## 6. Persistence Boundary

### 6.1 Amount-bearing proposals

`AMOUNT_PROPOSAL` continues to use the existing `BusinessProposal` and immutable
revision lineage. Its positive amount, currency, Project, approval, and approved
envelope contracts remain unchanged. Non-financial fields may be typed
supplements only when admitted by a versioned schema; they cannot neutralize
the mandatory amount.

### 6.2 Project applications

`PROJECT_APPLICATION` continues to use the Project application lifecycle. A
requested budget can be represented by the admitted Project contract, but the
document must not create a second Project through `BusinessProposal`.

### 6.3 Non-financial approval documents

`NON_FINANCIAL_APPROVAL` uses an additive `ElectronicApprovalDocument` aggregate
with:

- tenant, owner, company, policy-governed nullable Project Code, and document
  type/version;
- stable document identity and immutable revision identity;
- required user-facing title, typed payload, template digest, and payload
  digest;
- lifecycle `DRAFT -> SUBMITTED -> APPROVED | REJECTED | CANCELLED`;
- selected approval-line reference and exact WC case/stage lineage;
- attachment references under the existing protected object boundary;
- optimistic revision and idempotency controls;
- immutable approval/rejection receipt and requester-visible result.

Non-financial does not imply Project-scoped. A missing Project Code is valid
when the catalog policy is `OPTIONAL` or `FORBIDDEN`; a supplied Project Code is
rejected for `FORBIDDEN`. Leave and other personal requests must therefore be
persisted and approved without a fabricated Project binding.

The logical aggregate is frozen here. W80-CA00J.3 must decide the smallest
physical schema after auditing existing stores. A generic unbounded JSON dump,
zero-amount proposal, or overloaded `ApprovedDocumentEnvelope` is forbidden.

### 6.4 Reports and domain registrations

`DOMAIN_REPORT` may use the same approval shell, but approval does not silently
create a legal, HR, travel, manufacturing, supplier, or security master record.
The catalog declares whether the approved document is itself the terminal
record or whether a typed outbox/effect creates a separate domain record.
Missing downstream ownership leaves the type inactive.

## 7. Traditional Draft Entry and API Boundary

### 7.1 User journey

The authenticated Web provides:

```text
전자결재 -> 새 문서 작성 -> 문서 유형 선택 -> 초안 작성/저장
-> 사용자 검토/수정 -> 결재선 확인/선택 -> 명시적 상신
```

The selector supports category grouping and name search. It shows only active,
effective definitions allowed by fresh OA authority. The form uses the exact
catalog definition and template version captured when the draft is created.
The renderer starts with the template title and ordered fields, clearly marks
required inputs, and shows a Project selector only when the catalog Project
policy is `REQUIRED` or `OPTIONAL`.

Changing document type after material data has been entered is not an in-place
conversion. The user must discard or copy admitted compatible fields into a new
draft so that schema and approval lineage remain unambiguous.

### 7.2 EOS API

EOS provides protected catalog and draft commands, including the equivalent of:

- list/get active catalog definitions;
- create a draft from an admitted definition;
- get owner-scoped draft and immutable revisions;
- append a validated revision;
- preview/select approval line where permitted;
- submit the exact latest revision;
- cancel an eligible draft;
- list owner-visible documents and status.

Commands are tenant-, owner-, definition-version-, idempotency-, and hash-bound.
The API accepts canonical decimal strings, codes, and typed payloads rather than
localized display text.

### 7.3 AE API and Web

AE exposes authenticated user-facing projections and commands. It forwards
signed service identity and user authority to EOS, maps typed failures, and
never becomes the business SoR. The browser does not hold a service token,
query EOS directly, or determine approval and activation policy.

### 7.4 IA and menu convergence

IA-assisted creation and traditional menu creation converge before persistence:

1. both select an active catalog definition;
2. both materialize the same typed owner draft command;
3. both require user review and explicit submit;
4. both use the same EOS aggregate, revision, approval, and authority checks.

An LLM may propose field values but cannot activate a document type, bypass a
required field, choose an unauthorized approver, or submit on behalf of the
user without the existing explicit command boundary.

## 8. Five-Currency Money Contract

### 8.1 Canonical policy

| Currency | Display/input fraction digits | Example | Rule |
| --- | ---: | --- | --- |
| KRW | 0 | `KRW 1,234,567` | No fractional user input |
| USD | 2 | `USD 1,234.50` | Exactly two digits when displayed |
| JPY | 0 | `JPY 1,234,567` | No fractional user input |
| CNY | 2 | `CNY 1,234.50` | Exactly two digits when displayed |
| VND | 0 | `VND 1,234,567` | No fractional user input |

All proposal and voucher amounts are right-aligned and use tabular numerals.
Currency codes remain visible; symbols alone are insufficient. Negative values
are accepted only where the domain contract permits them, never because the
shared input happens to parse a minus sign.

### 8.2 Input and wire representation

A shared `MoneyInput` and formatter must:

- keep the editable value as a canonical decimal string, not a JavaScript
  floating-point authority;
- separate display grouping from the submitted value;
- reject excess fraction digits before mutation;
- preserve empty, zero, negative, and invalid states distinctly;
- support keyboard, paste, IME, screen reader, and mobile input;
- return `{ currency_code, amount }` with an uppercase ISO code and normalized
  decimal string;
- use the same formatting policy in proposal, approval, Workspace, voucher,
  table, and print-oriented projections.

Existing `Numeric(20,4)` persistence may retain four decimal places internally.
The UI policy does not round a submitted amount silently. FX rates and converted
base amounts have separate precision contracts and are not reformatted as
transaction money by this component.

### 8.3 Scope limits

One amount-bearing proposal or VoucherCandidate retains one canonical currency
unless its existing authoritative contract explicitly supports more. This
amendment does not introduce browser-side FX conversion, exchange-rate lookup,
or mixed-currency balancing.

## 9. Security, Privacy, and Accessibility

- Catalog visibility is filtered by authenticated tenant, role, effective
  interval, privacy classification, and OA action.
- Draft list/read/update/submit remains owner scoped unless an explicit
  reviewer or administrator authority applies.
- Sensitive HR, resignation, payroll, legal, and security forms use stricter
  projections and retention; generic list APIs must not expose their payload.
- Form schemas are declarative data, not executable scripts or trusted HTML.
- Attachments reuse protected upload, object-reference, tenant, malware, size,
  and digest boundaries.
- Rejection reasons, comments, and free text are display-safe and never become
  executable authority input.
- Document selector, form controls, money fields, validation summaries, and
  approval controls must be keyboard accessible and carry explicit labels.

## 10. Implementation Slices

### W80-CA00J.1: Forty-Six-Type Inventory and Contract Compatibility Audit

- Freeze the 46-entry inventory and candidate operation identities.
- Audit existing BusinessProposal, Project application, approval, attachment,
  and domain-record compatibility.
- Resolve ambiguous owner, privacy, amount, and post-approval classifications.
- Add a guard proving every candidate has exactly one aggregate class and no
  duplicate active identity.

### W80-CA00J.2: Versioned Document Catalog and Activation Policy

- Implement the EOS-owned immutable versioned catalog and activation lifecycle.
- Add protected catalog reads, definition digests, aliases, effective intervals,
  declarative template definitions/digests, renderer compatibility, Project
  policy, and fail-closed activation.
- Seed the 46 candidates as inactive definitions; activate no unsupported form.

### W80-CA00J.3: Non-Financial Electronic Approval Persistence

- Complete the storage-fit audit and implement the minimal additive
  `ElectronicApprovalDocument` and immutable revision structure.
- Persist a required title, template digest, validated typed payload, and a
  catalog-policy-governed nullable Project Code.
- Reuse WC approval, generalized wait/event, attachment, outbox, replay, and
  signed trust contracts.
- Prove non-financial documents do not enter `BusinessProposal` and amount
  proposals retain their positive-amount invariant.

**Checkpoint Gate:** after W80-CA00J.3, run schema/API compatibility, migration,
tenant/owner, replay, and existing proposal regression checks.

### W80-CA00J.4: Catalog API and Traditional Draft Entry

- Add AE protected catalog/draft facades and the authenticated new-document UI.
- Implement category/search selection, schema-driven forms, save/revise,
  approval preview/selection, explicit submit, status, and safe failure states.
- Converge IA-assisted and menu-driven creation on the same typed draft command.

### W80-CA00J.5: Shared MoneyInput, Formatter, and Five-Currency Policy

- Replace local amount formatting on admitted proposal, approval, Workspace,
  and voucher surfaces.
- Enforce KRW/USD/JPY/CNY/VND fraction, alignment, decimal-string, and
  accessibility contracts.
- Add locale, paste, invalid value, large amount, negative-policy, and responsive
  layout tests.

**Checkpoint Gate:** after W80-CA00J.5, run Web contract/component tests,
authenticated menu navigation, catalog form, and five-currency visual checks.

### W80-CA00J.6: PostgreSQL, Playwright, and Repository Protected Closure

- Run actual EOS/AE/WC/OA PostgreSQL migrations and protected restart/replay
  acceptance.
- Execute at least one amount proposal, one Project application, one
  non-financial approval, one rejection, and one retired/inactive catalog case.
- Capture authenticated Playwright evidence for selector, draft, approval line,
  rejection, status, and all five currency presentations.
- Verify tenant/owner/privacy isolation, IA/menu convergence, no duplicate
  approval mutation, and zero residue.
- Run the current two-lane Repository Full Gate followed by serial protected
  acceptance and publish the final As-Built evidence.

Remote generation is required only for the IA-assisted convergence case in
W80-CA00J.6. Catalog, persistence, traditional entry, currency, and most
protected tests must remain deterministic without a remote provider.

The IA convergence case is implemented through the controlled amendment
`W80-CA00J.6A: IA Electronic Approval Draft Activation Closure`. The amendment
must close before this parent Slice runs its DGX live convergence and final
protected closure. IA activation may create only an owner-scoped DRAFT through
the same EOS command as the menu; it must never auto-submit.

## 11. Acceptance Matrix

| Requirement | Acceptance |
| --- | --- |
| 46-type coverage | Exactly 46 unique definitions are classified; duplicates and unclassified entries fail |
| Activation safety | Inactive, retired, incompatible, or unauthorized definitions cannot create drafts |
| Aggregate separation | Non-financial drafts cannot mutate `BusinessProposal`; amount proposals still require a positive amount |
| Project attribution | Project Code is required, optional, or forbidden by the exact catalog definition; personal documents need no fabricated Project |
| Template | Every admitted type has an immutable declarative template and digest; historical drafts remain bound to their original definition |
| Traditional entry | Authenticated user can select an admitted type, save/revise a draft, review the line, and explicitly submit |
| IA convergence | IA and menu paths create equivalent typed drafts and pass the same authority boundary |
| Version integrity | Draft/revision/approval retain exact catalog version, schema digest, and payload digest |
| Currency | KRW/JPY/VND show 0 decimals; USD/CNY show 2; all amounts are right-aligned and string-safe |
| Approval | Existing WC stages, SoD, rejection reasons, replay, and ACK-loss behavior remain authoritative |
| Privacy | Cross-tenant, cross-owner, and restricted-type reads fail closed without payload leakage |
| Retirement | No new retired draft is possible; historical authorized reads remain available |
| Operations | Restart/replay is idempotent and zero-residue cleanup is proven |
| Repository | Focused tests, Checkpoints, PostgreSQL/Playwright evidence, and Full Gate pass exact head |

## 12. Non-Goals

This amendment does not:

- implement all 46 domain workflows or activate all catalog entries;
- replace WC approval, OA authorization, EOS accounting, or Project lifecycle;
- turn the catalog into executable code or allow arbitrary browser schemas;
- add HR/payroll, travel, procurement, manufacturing, legal, security, or IT
  domain systems;
- implement mixed-currency vouchers, FX conversion, or automatic rate lookup;
- add a second queue, approval engine, Workspace result pipeline, or Agent
  runtime;
- migrate historical records without an explicit compatibility and rollback
  decision.

## 13. Stop Conditions

Implementation must stop and request a decision when:

- an entry cannot be assigned one authoritative aggregate and owner;
- a non-financial form would require weakening `BusinessProposal` constraints;
- a catalog schema could execute code or bypass server validation;
- an active definition lacks an admitted renderer, handler, OA action, approval
  policy, privacy class, retention rule, or downstream owner;
- a migration would rewrite immutable proposal, approval, voucher, Journal, or
  Project history;
- one currency amount would be silently rounded or converted;
- Playwright requires a fixture-only branch or bypasses authenticated product
  APIs;
- Full Gate or protected acceptance drops below the current exact-head quality
  baseline.

## 14. Closure Contract

W80-CA00J closes only when the repository can prove that:

1. all 46 requested types have stable, unique, versioned catalog identities and
   explicit activation states;
2. amount-bearing, Project, non-financial, and report records follow separate
   authoritative persistence contracts;
3. no non-financial document is represented as a zero or fabricated monetary
   `BusinessProposal`;
4. Project attribution follows each definition's required/optional/forbidden
   policy, and personal non-financial documents work without a Project Code;
5. every admitted document version binds an immutable minimal template, title,
   typed payload, and template digest;
6. menu-driven and IA-assisted creation converge on the same typed, protected,
   user-reviewed draft boundary;
7. KRW, USD, JPY, CNY, and VND are consistently entered and displayed across
   admitted proposal and voucher surfaces;
8. actual PostgreSQL, authenticated Playwright evidence, restart/replay,
   privacy isolation, zero residue, and the Repository Full Gate pass exact
   head.

Until those conditions are met, the 46-type catalog remains a controlled design
inventory and must not be represented as a fully operational groupware product.

## 15. As-Built Closure

W80-CA00J.1 through W80-CA00J.6 and the corrective W80-CA00J.6A amendment are
implemented and closed. Actual AE/EOS/WC/OA PostgreSQL acceptance, authenticated
Playwright evidence, restart/replay and zero-residue checks, service Slice Gates,
and the exact-head Repository Full Gate passed.

The final evidence index is
[`mybee_phase1_w80_ca00j6_postgres_playwright_repository_protected_closure.md`](../../slices/mybee_phase1_w80_ca00j6_postgres_playwright_repository_protected_closure.md).
Catalog admission remains distinct from domain activation: this closure does
not claim that all 46 definitions have complete downstream business workflows.
