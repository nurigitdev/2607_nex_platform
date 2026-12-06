# NeX MyBee W80-CA00P Project Application Authority-Derived Defaults, Evidence, and Rejection Closure v1.0

**Status:** CLOSED

**Predecessor:** W80-CA00O.8

**Boundary:** authenticated applicant -> authority-derived Project owner,
company, and default NVT Project -> selectable active Tenant PM and members ->
immutable Project application overview and attachment manifest -> committee
review -> requester-visible terminal rejection receipt

## 1. Purpose

W80-CA00O closed the installed Project application, committee approval, ACTIVE
Project, entitlement, and Project Agent handoff path. Its first user-facing
application form still exposes authority-owned values as editable browser
inputs, accepts free-form PM and member identifiers, and does not preserve a
Project overview or Project-application attachment manifest. The committee can
decide the application, but the approver projection does not expose the exact
business material and the requester projection does not expose the terminal
rejection reason.

W80-CA00P closes those installed-product gaps without creating another Project
workflow. Existing EOS application revisions, WC BUSINESS_FORMAL decisions,
OA user authority, EOS organization, private attachment storage, and Project
handoff behavior remain authoritative.

## 2. Canonical Decisions

### 2.1 Applicant and Project owner

- `applicant_subject_id` remains the immutable audit principal and is derived
  from the authenticated session.
- the current product profile fixes `project_owner_subject_id` to that same
  authenticated principal;
- the browser displays one read-only Project owner field and does not submit an
  independently editable owner;
- EOS validates the owner/applicant equality for this admitted product command;
- the storage model retains separate applicant and owner fields so a future
  explicitly governed delegated-application profile does not require history
  rewriting.

### 2.2 Company and default NVT Project

- each Tenant has exactly one ACTIVE reserved default NVT Project admitted for
  ordinary Project applications;
- Tenant provisioning or an idempotent admission command creates that default;
- application creation resolves the default NVT Project on the server and the
  browser never selects or submits it;
- company authority is resolved from the applicant's ACTIVE PRIMARY
  organization membership and its COMPANY ancestor to an ACTIVE EOS Legal
  Entity;
- no membership, no matching company, multiple primary memberships, or an
  ambiguous company mapping fails closed;
- application revisions continue to freeze the resolved `company_id` and
  `nvt_project_id` for audit and replay.

### 2.3 PM and member directory

- PM and members are selected from an owner-scoped projection of ACTIVE,
  same-Tenant OA users with EOS organization context;
- the UI displays account, name, and department/organization name;
- commands persist stable `subject_id` identities only;
- inactive, unknown, duplicate, and cross-Tenant subjects remain rejected by
  fresh OA validation at submission.

### 2.4 Overview and attachments

- `overview` is bounded business text stored inside the immutable EOS Project
  application revision and included in its semantic hash;
- attachment bytes remain in the existing private object-storage boundary;
- the revision stores an immutable owner-scoped attachment manifest reference,
  digest, count, and total size rather than file bytes;
- draft revision binds the exact manifest before explicit submission;
- committee approval binds the exact revision hash and therefore the exact
  overview and manifest;
- after submission, attachment mutation is prohibited.

### 2.5 Committee and rejection projection

- committee reviewers receive a user-facing Project application projection
  containing request code, name, purpose, owner, PM, company, date range,
  currency, overview, member directory labels, and attachment manifest;
- attachment download remains authenticated, same-Tenant, owner-or-active-
  approver scoped and never exposes the private object reference;
- BUSINESS_FORMAL rejection continues to require a non-empty WC decision
  comment;
- EOS keeps the immutable decision receipt and AE projects rejection date/time
  and reason to the original requester;
- rejected applications remain terminal and are never revised or resubmitted.

### 2.6 Presentation

- service contracts retain ISO `YYYY-MM-DD`; Korean Web presentation uses
  `YYYY/MM/DD`;
- application currency defaults to `KRW` and is restricted to `KRW`, `USD`,
  `JPY`, `CNY`, `VND`, and `EUR`;
- browser-native locale-dependent date rendering is not accepted as evidence
  of the Korean display contract.

## 3. Storage and Migration Decision

The existing append-only `eos_project_app_revision.payload_json` is the SoR for
overview and immutable manifest metadata. No new Project application aggregate
or queue is allowed. A migration is admitted only for the minimal authority
binding or private attachment metadata that cannot be represented safely by an
existing table. Attachment binaries must not be stored in EOS revision JSON.

The implementation must stop for a decision if it cannot establish an
unambiguous organization-to-Legal-Entity binding without convention-only
string matching.

## 4. Slice Plan

### W80-CA00P.1: Authority-Derived Owner, Company, and Default NVT

- remove owner, company, and NVT selection from browser commands;
- add server-side authenticated owner and authority resolvers;
- provision and resolve one Tenant default NVT Project idempotently;
- fail closed on missing or ambiguous authority.

### W80-CA00P.2: PM and Member Directory Projection

- add an owner-scoped active Tenant directory projection;
- join OA identity with EOS primary organization membership;
- implement PM and multi-member selectors with account, name, and department;
- persist only canonical subject identities and roles.

### W80-CA00P.3: Overview and Immutable Attachment Manifest

- add bounded overview to Project application revision contracts;
- reuse private object storage and bind an immutable attachment manifest;
- include manifest semantics in the application request hash;
- reject post-submission mutation, cross-owner access, and tampering.

### W80-CA00P.4: Committee Detail Projection and Attachment Access

- enrich the Project application BUSINESS_FORMAL projection;
- provide protected attachment list/download for the active approver;
- prove the review projection is bound to the exact submitted revision;
- expose no raw private object reference or internal JSON.

### W80-CA00P.5: Requester Rejection Receipt and Form Presentation

- project rejection date/time and mandatory reason to the applicant;
- add the read-only owner, Korean dates, six-currency selector, overview, and
  directory-backed member presentation;
- retain terminal rejection and optimistic-concurrency behavior.

### W80-CA00P.6: Protected Acceptance and As-Built Closure

- run actual OA, AE, WC, and EOS PostgreSQL migration/state acceptance;
- run authenticated Playwright application, review, attachment, approval, and
  rejection journeys with screenshots;
- prove replay, restart, ACK loss, cross-Tenant denial, manifest tamper denial,
  default-resolution fail-closed behavior, and zero residue;
- run the admitted Repository Full Gate and record As-Built evidence.

## 5. Prohibited Shortcuts

The implementation must not:

- trust hidden browser owner, company, NVT, Tenant, or applicant fields;
- select the first NVT Project or Legal Entity returned by a collection;
- resolve company membership through an undocumented name match;
- add Tenant-, Project-, or live-journey-specific dictionaries;
- store attachment bytes in EOS Project application JSON;
- expose private object references to the browser;
- copy mutable display labels into an authorization decision;
- make rejection reason optional in the API while requiring it only in Web;
- create a second approval workflow, queue, or Project aggregate.

## 6. Closure Criteria

W80-CA00P closes only when all six Slices are implemented, each focused gate
passes without lowering coverage, protected PostgreSQL and Playwright evidence
passes, and the exact-head Repository Full Gate records no authority-owned
browser field, cross-Tenant leak, mutable submitted attachment, missing
rejection receipt, or test-only Project outcome shortcut.

## 7. As-Built Closure

W80-CA00P.1 through W80-CA00P.6 are implemented and closed. The installed
product path derives owner, company, and default NVT authority on the server;
uses an ACTIVE same-Tenant user and organization directory for PM/member
selection; binds overview and immutable private attachment metadata into the
application revision; exposes the exact revision to committee reviewers; and
projects the terminal rejection timestamp and mandatory reason to the original
requester.

The protected installed journey passed with actual OA, AE, WC, and EOS
PostgreSQL state, RustFS, OpenBao, Qwen3.8-Flash-Next generation, and
authenticated Playwright. It created ACTIVE Project `T097D260001`, retained
request code `T097R260001`, synchronized four Project grants and one Project
Agent, and separately proved rejected request `T097R260002` with timestamp and
reason. Replay, restart, cross-Tenant denial, attachment integrity, and zero
residue all passed. The journey produced 23 screenshots under
`reports/mybee/w80-ca00m10-tenant-to-journal/`.

Product runtime acceptance and the nine-image OCI release set were recorded at
revision `b8a6a4af42df14a1cb8d8253c8376dee9cea08a2`. Subsequent commits changed
only tests, quality inventory, and the MyBee platform contract lock. The final
Repository Full Gate therefore ran at revision
`785a073d7bc8cbbc1446cb88f8f84a3cd7f8c9f3` with run ID
`w80-ca00p6-20261206-r4` and passed 1,931 test files. Coverage was statement
`96.01%` and branch `94.75%`; product coverage was `98.09%` / `96.44%` and
harness coverage was `93.53%` / `91.43%`. Contract validation passed 282
schemas, 322 examples, 260 negative examples, and 10 OpenAPI documents. AE Web
passed 434 Node tests, 231 React tests, typecheck, production cutover, and Full
Web Acceptance with six journeys, 71 checks, and 16 screenshots.

No Project workflow, queue, or database migration was added by this amendment.
The authoritative As-Built record is
`docs/slices/mybee_phase1_w80_ca00p6_protected_acceptance_and_asbuilt_closure.md`.
