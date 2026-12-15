# NeX MyBee W80-CA00U Product-Grade Stateful Live Journey Reconciliation and Fixture Elimination Boundary v1.0

**Status:** CLOSED / AS-BUILT (2026-12-15)

**Predecessors:** W80-CA00Q, W80-CA00R, W80-CA00S.8B v1.1, W80-CA00T

**Boundary:** protected product provisioning -> Project application and initial
Budget -> immutable approval/consent/reference lines -> Business Proposal ->
SpendExecution and evidence -> VoucherCandidate and accounting approval ->
PostedJournal -> Project Budget/P&L reconciliation -> restart/replay and
zero-residue closure

**Primary decision:** extend and reconcile the existing `TEST_MYBEE_001..008`
journey. Do not create a parallel scenario engine, second checkpoint store, or
scenario-specific product runtime.

**Database migration:** Not expected. The amendment changes acceptance
orchestration, protected profile contracts, residue audits, and evidence. If a
product schema or authority migration becomes necessary, implementation stops
for an explicit design decision.

## 1. Purpose

The existing stateful MyBee journey proved Tenant provisioning, organization,
employee and authority setup, Project rejection/re-entry, Business Proposal
approval, Voucher correction and posting, Project P&L, restart, replay, and
zero residue. Subsequent amendments added material product behavior:

- ROUGH and ACCOUNT_DETAILED initial Project Budget intent;
- atomic Project and initial Budget activation;
- separate organizational `APPROVAL`, functional `CONSENT`, and non-blocking
  `REFERENCE` lines;
- direct-principal and role-pool authority resolution;
- immutable line revisions and line hashes; and
- finance-authorized ROUGH detail admission.

These boundaries have focused, PostgreSQL, and Playwright evidence, but are not
yet represented in one end-to-end `TEST_MYBEE_001..008` installed journey. A
focused mocked browser test must not be mistaken for installed product proof,
and a historical fixture-backed module must not become reachable merely because
it remains importable in a product image.

This amendment reconciles the existing journey with the current product and
defines the evidence required before W80 main implementation proceeds.

## 2. Authority and Precedence

- W80-CA00Q remains authoritative for the stateful `TEST_MYBEE_001..008`
  checkpoint order, protected profile admission, restart/replay, and
  zero-residue semantics.
- W80-CA00R remains authoritative for installed identity, display-name,
  evidence-aware Account semantics, and optional headed Playwright.
- W80-CA00S.8B v1.1 remains authoritative for ProjectBudgetIntent, composite
  Project approval, and atomic initial Budget activation.
- W80-CA00T remains authoritative for the three human-participation lines,
  immutable line revision, OA authority, WC routing, and reference delivery.
- This amendment takes precedence only for how those completed product
  boundaries are exercised and admitted as one installed journey.
- EOS, OA, WC, AE, WA, CX, MO, and AG ownership does not move.

## 3. Source-Backed Current Inventory

| Journey | Current mutation path | Mock/fixture status | DB access | CA00U decision |
| --- | --- | --- | --- | --- |
| `Q1 / TEST_MYBEE_001` | Web and protected AE administration facade | protected input profile | evidence reads | retain and extend authority assertions |
| `Q2 / TEST_MYBEE_002` | Web Project application and AE administration facade | synthetic attachment input | evidence reads | extend with Budget and three-line route proof |
| `Q3 / TEST_MYBEE_003` | Web Business Proposal rejection/re-entry | protected scenario input | evidence reads | rebind to current line model |
| `Q4 / TEST_MYBEE_004` | Web three-stage Business Proposal approval | protected scenario input | evidence reads | prove consent/reference and line hash |
| `Q5 / TEST_MYBEE_005` | Web dinner expense, evidence, accounting approval, posting | synthetic receipt input | evidence reads | retain, add Budget consumption lineage |
| `Q6 / TEST_MYBEE_006` | Web taxi expense, evidence, accounting approval, posting | synthetic receipt input | evidence reads | retain, add role-pool and authority-revocation variants |
| `Q7A / TEST_MYBEE_007` | protected Project P&L product operation | protected scenario input | evidence reads | reconcile Budget, actual, Journal, and P&L |
| `Q8 / TEST_MYBEE_008` | operational closure | no business mutation shortcut | evidence reads | extend residue and package audits |
| `CA00S.8B.7` | installed Q1/Q2 detailed and ROUGH modes | protected profile and attachment input | evidence reads | merge its coverage into Q1/Q2 |
| `CA00T.7` | intercepted browser routes | fixed mocked projections | none | focused UI evidence only; never installed closure |

Current productization protections are useful but incomplete:

- the CA00Q residue guard rejects `TEST_MYBEE_`, `W80-CA00Q`, and equivalent
  scenario markers from selected Python product roots;
- canonical topology admission rejects demo runtime commands and `NEX_AE_DEMO_*`
  environment residue;
- product source still contains historical `p8_demo_*`, `golden_a_*`, and
  compatibility modules, some of which remain importable or expose replay-only
  identities;
- the existing residue guard does not by itself prove that those modules are
  unreachable from the installed import graph, absent from active environment
  configuration, or excluded from newly selected product capabilities; and
- the Web product source must be included in scenario-residue scanning, while
  Playwright and deployment scripts remain separately classified harness code.

CA00U therefore requires a source, import-graph, packaged-file, environment,
capability-selection, and runtime-readiness inventory before declaring fixture
elimination complete. Historical replay compatibility may remain, but it must
be explicitly classified and unable to serve new work.

## 4. Evidence Classes and Fixture Policy

### 4.1 Class A: Installed Product Evidence

Class A is required for CA00U closure.

- canonical Docker Compose and admitted product images;
- actual service-owned PostgreSQL test databases;
- actual OpenBao, RustFS, signed trust, workers, dispatchers, and outboxes where
  required by the exercised path;
- product state mutation only through the Web or a public protected AE facade;
- no Playwright route interception, fabricated API response, direct repository
  call, or direct SQL mutation;
- SQL in the harness is read-only evidence collection; and
- screenshots follow successful semantic DOM and authoritative DB assertions.

### 4.2 Class B: Focused UI Evidence

Route interception and fixed browser projections are allowed only for focused
rendering, accessibility, layout, and negative UI behavior. Class B evidence
cannot satisfy an installed journey, authority, persistence, restart, or
cross-service acceptance item.

### 4.3 Class C: Unit and Contract Fixtures

Synthetic principals, amounts, Project counts, attachments, receipts, and
negative payloads are allowed as test inputs. They must remain outside product
behavior, be hash-bound where persisted, and may not choose authority, account,
Project, approval outcome, or business state on behalf of the product.

### 4.4 Historical Quarantine

Legacy P8 Demo and Golden A modules may remain only when all of the following
are true:

1. new capability selection is denied;
2. canonical Compose does not invoke their process or environment profile;
3. no active product factory imports them for new work;
4. any compatibility use is replay-only and observable;
5. installed readiness does not require fixture files; and
6. removal is deferred only by an identified historical replay contract.

## 5. Protected Live Profile v2

The existing profile evolves through a versioned v2 schema. v1 remains readable
for historical receipts but cannot satisfy CA00U closure.

The v2 profile contains protected test inputs, not runtime policy:

- Tenant and Company identity requested for the run;
- organization hierarchy and actors by semantic alias;
- Role/Group expectations and authority responsibilities;
- Project owner, manager, members, purpose, period, currency, attachments, and
  initial Budget mode;
- ROUGH ceiling or ACCOUNT_DETAILED Account lines and rationale;
- approval-policy expectations expressed as role/position selectors, not fixed
  principal IDs in product code;
- consent and reference participant selectors;
- two-stage and three-stage proposal cases, including rejection points;
- dinner and taxi expense evidence inputs;
- expected period and Project scope for P&L reconciliation; and
- restart, replay, revocation, ACK-loss, cross-Tenant, and cleanup variants.

Actual names, contacts, credentials, tokens, and private binary content remain
outside the repository. The admitted receipt stores only normalized identities,
hashes, counts, and redacted projections.

The profile may describe any valid Tenant, organization depth, Project member
count, Budget mode, Account-line count, amount, currency, and approval/consent/
reference composition. Product code must not contain VO00, fixed Project counts,
fixed ratios, fixed amounts, or scenario aliases.

## 6. Canonical Stateful Journey

### TEST_MYBEE_001: Product Provisioning

1. Platform Admin creates the Tenant.
2. Tenant Admin is delegated and activates a session.
3. Company, organization hierarchy, employees, Role/Group, and effective
   authorization are created through the Web or protected AE facade.
4. Project committee, finance approver, optional HR authority, and reference
   recipients are resolved from OA-backed product administration.
5. The journey proves no direct business DB mutation occurred.

### TEST_MYBEE_002: Project and Initial Budget

1. The requester creates a Project application with owner, manager, members,
   attachment, and ROUGH or ACCOUNT_DETAILED Budget intent.
2. The immutable revision binds Project content, Budget intent, attachments,
   and selected line revision/hash.
3. One case routes organizational approval, mandatory finance consent, optional
   additional consent, and non-blocking references.
4. One revision is rejected, corrected as a new DRAFT revision, resubmitted,
   and approved.
5. The approved Project code, ACTIVE state, OA entitlement, PA synchronization,
   initial Budget authority, and spending readiness are verified.
6. ROUGH mode remains blocked until finance-admitted exact detail exists.

At least one installed variant uses ACCOUNT_DETAILED and one uses ROUGH. At
least one reference ACK-loss variant proves finalization remains non-blocking.

### TEST_MYBEE_003: Two-Stage Business Proposal Re-entry

- create and review a Project-scoped proposal;
- route amount-derived organizational approval and required consent/reference;
- reject at an intermediate stage;
- preserve the terminal case and immutable line revision;
- create a corrected proposal revision and new case; and
- approve through the two-stage route.

### TEST_MYBEE_004: Three-Stage Business Proposal

- exercise a distinct amount/policy band;
- prove three organizational decision stages in order;
- exercise direct-principal or role-pool consent distinct from TEST_MYBEE_003;
- prove references receive owner-safe notification without decision authority;
- verify final ApprovedDocumentEnvelope and Project lineage.

### TEST_MYBEE_005 and TEST_MYBEE_006: Spend, Evidence, Voucher, and Posting

Each expense journey must:

1. originate from a finally approved Business Proposal;
2. record explicit SpendExecution and evidence review;
3. create a VoucherCandidate only after evidence is ready;
4. support requester review and immutable Candidate revision;
5. route accounting approval through direct or atomic role-pool claim;
6. reject once, attach or amend evidence, create a latest revision, and
   explicitly resubmit;
7. post exactly one immutable Journal from the latest approved revision; and
8. preserve Proposal -> SpendExecution -> Evidence -> VoucherCandidate ->
   approval -> PostedJournal lineage.

The two journeys use different account semantics and authority-routing modes.
The harness cannot choose an Account by scenario-specific product fallback.

### TEST_MYBEE_007: Budget, Actual, and Project P&L

- reconcile approved initial Budget and any admitted amendment;
- prove PostedJournal direct cost and Budget consumption lineage;
- refresh Project P&L through the product operation;
- compare Budget, committed/spent actual, residual availability, and Project
  operating result for the requested period; and
- prove deterministic replay and rebuild.

### TEST_MYBEE_008: Operational Closure

- restart OA, AE, WC, EOS, workers, and relevant dependencies;
- replay every completed stage without duplicate business mutation;
- inject bounded ACK loss and lease recovery;
- revoke pending authority and prove fail-closed behavior;
- reject cross-Tenant access;
- verify queue, outbox, wait, object, and database cleanup residue; and
- freeze the evidence manifest and screen inventory.

## 7. Three-Line Installed Acceptance

The installed journey must prove all of the following without route mocks:

- requester is visible but is not an approval decision actor;
- approval follows the fresh requester-relative organization ladder;
- consent does not use a fabricated organization position;
- direct and role-pool consent enforce fresh OA authority and SoD;
- reference recipients cannot approve, reject, claim, or block finalization;
- manual line changes cannot remove mandatory gates or lower the policy ceiling;
- line revision and semantic hash remain immutable after submission;
- rejection terminalizes the case and resubmission creates new document, line,
  and case identities; and
- authority revocation, concurrent claim, replay, restart, and ACK loss remain
  deterministic.

## 8. Playwright and Screen Evidence

Installed Playwright runs against the canonical HTTPS Web endpoint and real AE
facade. `page.route`, `browserContext.route`, response fulfillment, and local
API object fabrication are forbidden in the Class A runner.

Screenshots use one monotonically increasing sequence for the whole journey:

`001_<semantic-stage>.png`, `002_<semantic-stage>.png`, and so on.

Every screenshot follows:

1. a semantic DOM assertion;
2. an authoritative API or DB invariant;
3. secret and private-content redaction; and
4. insertion into a hash-bound screen manifest.

Focused Class B screenshots are stored under a separate directory and cannot
appear in the installed manifest.

## 9. Database and Mutation Guard

- Harness SQL must be statically admitted as read-only `SELECT`/CTE evidence.
- Product mutations through SQLAlchemy sessions, repositories, raw SQL,
  `psql`, or migration helpers are forbidden in the journey runner.
- Setup mutations use the same public AE administration facade available to
  the product UI.
- Evidence queries use service-owned credentials and cannot cross ownership
  boundaries through one superuser connection.
- A failed stage performs product-supported compensation or isolated test
  database cleanup; it cannot repair state by direct row mutation.
- Migration and index admission is verified before the first mutation.

## 10. Product Image and Residue Audit

The final gate inspects source and the built AE/OA/EOS images for:

- active imports of `p8_demo_*`, `golden_a_*`, demo fixture loaders, and
  historical scenario factories;
- `NEX_P8_DEMO_*`, `NEX_AE_DEMO_*`, fixture-path, and scenario-selection
  environment variables;
- fixture files included in active runtime search paths;
- new-work capability registrations using retired Golden A identities;
- Compose commands or healthchecks invoking demo runtime modules;
- `TEST_MYBEE_*`, CA00U, Tenant, Project, amount, ratio, or actor aliases in
  product Python and Web source; and
- package/import graph edges from current factories to historical quarantine.

Compatibility constants alone are not an automatic failure. Each residue must
be classified as active product, replay-only quarantine, test-only, or dead
code. Active fixture-backed product behavior blocks closure. Replay-only code
must have selection denial and an explicit retirement record.

## 11. Provider Boundary

- Tenant, organization, authority, menu Project creation, approval, consent,
  reference, evidence, accounting, posting, P&L, restart, and replay tests do
  not require a model provider.
- DGX generation is used only when the IA natural-language entry path is under
  test.
- A provider outage cannot prevent the deterministic menu journey or its
  administrative and accounting regression.
- Embedding and reranking are not required unless a separately admitted
  retrieval feature is explicitly exercised.
- Provider-backed and provider-neutral receipts are recorded separately.

## 12. Productization Rules

1. Product state changes occur only through the Web or public protected AE
   facade.
2. Direct DB mutation is forbidden; direct DB access is read-only evidence.
3. Test fixtures generate input data only and cannot implement behavior.
4. Tenant, Project count, approvers, amounts, ratios, and outcomes are not
   hardcoded in product code.
5. Mocked Playwright is focused UI evidence and is never installed acceptance.
6. DGX is limited to natural-language IA stages.
7. Existing generalized wait/event, RuntimeJob, JobQueue, WC claim, outbox,
   evidence, and checkpoint stores are reused.
8. No scenario-specific queue, table, worker, endpoint, or capability is
   introduced.
9. Existing immutable history and historical replay remain readable.
10. Every failure is typed and leaves an auditable, recoverable checkpoint.

## 13. Recommended Slice Plan

| Slice | Scope | Gate |
| --- | --- | --- |
| `W80-CA00U.1` | Q1-Q8 source, API, mock, fixture, SQL, import, package, and environment inventory | source-backed admission |
| `W80-CA00U.2` | protected Live Profile v2 schema, compatibility, admission, and redaction | contract gate |
| `W80-CA00U.3` | TEST_MYBEE_001 provisioning and authority foundation reconciliation | OA/AE/EOS protected gate |
| `W80-CA00U.4` | TEST_MYBEE_002 Project, Budget, three-line route, rejection/re-entry, and atomic activation | actual OA/WC/EOS/AE PostgreSQL checkpoint |
| `W80-CA00U.5` | TEST_MYBEE_003/004 two- and three-stage Proposal journeys with consent/reference | actual PostgreSQL and Playwright checkpoint |
| `W80-CA00U.6` | TEST_MYBEE_005/006 Spend, evidence, Voucher revision, role-pool accounting, and Posting | actual PostgreSQL, RustFS, and Playwright checkpoint |
| `W80-CA00U.7` | TEST_MYBEE_007 Budget/actual/P&L reconciliation and deterministic rebuild | EOS/AE/WA protected gate |
| `W80-CA00U.8` | TEST_MYBEE_008 restart, replay, ACK loss, revocation, cross-Tenant, and zero residue | installed resilience gate |
| `W80-CA00U.9` | mock-free full Playwright journey, `001_` screen manifest, and optional IA/DGX variant | installed live acceptance |
| `W80-CA00U.10` | product image residue closure, Repository Full Gate, and As-Built freeze | exact-head Full Gate |

Implementation proceeds one Slice at a time. The provider-neutral journey is
closed before the optional IA/DGX variant so model availability cannot hide a
product workflow defect.

### Implementation record

- `W80-CA00U.4A` closes the Project application three-line revision and
  non-blocking WC reference-delivery prerequisite by reusing the generic
  approval-line and WC work-item boundaries. See
  `docs/slices/mybee_phase1_w80_ca00u4a_project_application_three_line_reference_delivery.md`.
- `W80-CA00U.4` remains the parent closure boundary for Project rejection,
  corrected revision, resubmission, composite Budget approval, and atomic
  Project/Budget activation.
- `W80-CA00U.5A` closes the BusinessProposal product-activation prerequisite
  by reusing generic approval-line revision, scoped approval, WC role-pool
  consent claim, and non-blocking reference delivery. Actual PostgreSQL,
  Playwright, replay, and restart acceptance passed on 2026-12-14. See
  `docs/slices/mybee_phase1_w80_ca00u5a_business_proposal_three_line_product_activation.md`.
- `W80-CA00U.5` closed on 2026-12-14 after the TEST_MYBEE_003/004 v2-profile
  installed journey passed actual PostgreSQL, Playwright, role-pool consent,
  reference delivery, rejection/re-entry, restart, replay, and zero-residue
  checks. See
  `docs/slices/mybee_phase1_w80_ca00u5_business_proposal_live_closure.md`.
- `W80-CA00U.6A` closes the SpendExecution-to-Budget Commitment prerequisite
  for Voucher creation and correction. EOS now resolves current Budget
  authority generically, binds each EXPENSE line deterministically, preserves
  released revision history, and propagates `budget_commitment_id` through the
  protected MyBee and BusinessVoucher contracts without a migration. Focused,
  regression, coverage, and actual PostgreSQL gates pass. Exact-head OCI,
  actual PostgreSQL/RustFS/Playwright, restart/replay, Budget Consumption
  receipt, and zero-residue acceptance closed on 2026-12-14. Parent `.6` may
  resume with this prerequisite satisfied. See
  `docs/slices/mybee_phase1_w80_ca00u6a_spend_budget_commitment_voucher_lineage.md`.
- `W80-CA00U.6` closed on 2026-12-15 after the independent dinner and
  night-taxi installed journeys passed SpendExecution, immutable evidence
  correction, latest-revision Voucher submission, direct accounting approval,
  Budget Commitment/Consumption, NSL WRITE, PostedJournal, IA result
  publication, restart/replay, and zero-residue acceptance. The separate
  actual PostgreSQL role-pool concurrency gate remains authoritative for the
  multi-eligible accounting branch. See
  `docs/slices/mybee_phase1_w80_ca00u6_spend_voucher_posting_live_closure.md`.
- `W80-CA00U.7` closed on 2026-12-15 after the exact-head installed journey
  reconciled approved Budget, Budget Consumption, two immutable PostedJournal
  sources, and the current verified Project P&L projection. The generic
  read-only evidence contract proved `400,000 KRW` approved, `165,000 KRW`
  posted/consumed and reflected as direct cost, and `235,000 KRW` available.
  Actual PostgreSQL, RustFS, DGX, authenticated Playwright, exact replay,
  restart, 71 ordered screenshots, and zero-residue acceptance passed without
  adding a product endpoint, table, queue, migration, or scenario branch. See
  `docs/slices/mybee_phase1_w80_ca00u7_budget_actual_project_pnl_reconciliation.md`.
- `W80-CA00U.8` closed on 2026-12-15 after the runner's historical v1 Live
  Profile admission was aligned with the active v2 contract. One exact-head
  installed run completed `TEST_MYBEE_001..008`, 511 nested checks, seven
  PostgreSQL-backed ACK-loss/replay/atomic-claim/revocation checks, restart,
  cross-Tenant denial, 71 ordered screenshots, and zero residue. The terminal
  checkpoint binds the source revision, release set, AE product runtime,
  operational evidence, resilience receipt, and screen manifest. See
  `docs/slices/mybee_phase1_w80_ca00u8_installed_resilience_closure.md`.
- `W80-CA00U.9` closed on 2026-12-15 by promoting the Q1-Q8 evidence through a
  dedicated mock-free admission runner. Nine Class A installed journeys have
  no route interception, direct SQL business mutation, product repository
  shortcut, or indirect seed helper. All 71 PNG files form a contiguous
  `001_..071_` sequence and match the retained size/hash manifest. See
  `docs/slices/mybee_phase1_w80_ca00u9_mock_free_live_acceptance.md`.
- `W80-CA00U.10` closed on 2026-12-15 against implementation revision
  `a1d4e11c3716276ca5448dfd0afdaa254f8dd835`. The canonical nine-image OCI
  release set, non-root and packaged-entrypoint checks, product dependency
  audit, two-lane Repository Full Gate, contract suite, frontend suite, and
  release-tail audits passed. Aggregate coverage is `96.01%` statement and
  `94.50%` branch; product coverage is `98.00%` and `96.23%`. See
  `docs/slices/mybee_phase1_w80_ca00u10_repository_full_gate_asbuilt.md`.

## 14. Acceptance Matrix

CA00U closes only when:

1. Q1-Q8 use one admitted v2 profile and one ordered checkpoint lineage;
2. all business mutation uses Web or protected AE facade;
3. no harness SQL mutation or product repository call performs business work;
4. installed Playwright uses no route mock or fabricated response;
5. Project ROUGH and ACCOUNT_DETAILED variants both pass;
6. one Project case contains organizational approval and finance consent;
7. reference delivery is visible and non-blocking under ACK loss;
8. Project and Proposal rejection/re-entry preserve immutable history;
9. two- and three-stage Proposal routes both pass;
10. SpendExecution and evidence precede Voucher creation;
11. accounting direct and role-pool claim variants pass with SoD;
12. only the latest approved Voucher revision posts;
13. exactly one immutable Journal exists per admitted posting identity;
14. Budget, actual, Journal, and P&L lineage reconcile;
15. restart and replay create no duplicate Project, Budget, case, Voucher,
    Journal, or result;
16. authority revocation and cross-Tenant access fail closed;
17. cleanup proves zero queue, outbox, wait, object, and business residue;
18. screenshots begin at `001_`, are ordered, and follow semantic assertions;
19. active images and factories contain no fixture-backed new-work path;
20. provider-neutral and optional provider-backed outcomes are independently
    reproducible; and
21. Repository Full Gate preserves or improves the exact-head coverage floors.

## 15. Stop Conditions

Implementation stops for an explicit decision if it discovers a need to:

- mutate product state directly in a database to complete the journey;
- treat mocked browser evidence as installed acceptance;
- reactivate Golden A or P8 Demo selection for new work;
- add a scenario-specific queue, table, worker, endpoint, or capability;
- weaken OA authority, SoD, immutable history, or Tenant isolation;
- make deterministic administration or accounting depend on DGX; or
- introduce a product migration outside this frozen boundary.

W80-CA00U.10 is closed. The hash-bound Q1-Q8 installed receipts, mock-free
admission, exact-head release set, and Repository Full Gate jointly prove the
post-CA00T installed product baseline. Later work must preserve the frozen
productization, authority, immutability, Tenant-isolation, and zero-residue
boundaries recorded here.
