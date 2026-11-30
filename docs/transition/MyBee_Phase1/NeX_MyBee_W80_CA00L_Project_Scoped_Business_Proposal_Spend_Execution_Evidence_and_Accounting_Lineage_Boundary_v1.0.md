# NeX MyBee W80-CA00L Project-Scoped Business Proposal, Spend Execution, Evidence, and Accounting Lineage Boundary v1.0

**Status:** CLOSED / EXACT-HEAD PROTECTED ACCEPTANCE PASSED

**Closed:** 2026-12-01

**Final As-Built:**
[`mybee_phase1_w80_ca00l8_protected_postgresql_playwright_full_gate_closure.md`](../../slices/mybee_phase1_w80_ca00l8_protected_postgresql_playwright_full_gate_closure.md)

**Predecessor:** W80-CA00K

**Boundary:** Project-scoped amount-bearing proposal -> final business approval
-> approved spend execution -> receipt/tax-invoice evidence -> reviewed
VoucherCandidate -> accounting approval -> immutable PostedJournal -> Project
P&L and management allocation

**Database migration:** Expected. The current final Posting consumption ledger
cannot represent durable pre-Posting spend execution. Migration remains
additive and must reuse the existing Project, BusinessProposal,
ApprovedDocumentEnvelope, VoucherCandidate, Journal, object-storage, and P&L
authorities. Exact short table names and indexes are admitted only after the
storage-fit Slice; no existing table may be overloaded merely to avoid a
migration.

## 1. Purpose

MyBee has established a durable Project Code, amount-bearing
`BusinessProposal`, multi-stage business approval, reviewed VoucherCandidate,
accounting approval, immutable Journal, and Project P&L projection. The current
runtime nevertheless compresses an important operational interval: approved
allowance is consumed only when a VoucherCandidate is atomically Posted.

That compressed path is safe for accounting integrity but cannot express the
normal business interval in which:

1. a Project-scoped proposal is approved;
2. one or more expenses are actually incurred under that approval;
3. a receipt, tax invoice, card record, contract, or equivalent evidence is
   received;
4. the evidence is reviewed and converted into a VoucherCandidate;
5. accounting approval and Posting recognize the expense in the GL; and
6. the immutable PostedJournal contributes to Project actual P&L.

The missing interval also prevents one canonical business-number chain from
covering proposal, spend execution, voucher draft, and PostedJournal identity.
Assigning number formats before freezing this lineage would omit the spend
execution identity or incorrectly reuse internal UUIDs.

This amendment therefore freezes the domain and ownership boundary first.
Business-number formats and counters are designed only after this boundary is
accepted.

## 2. Primary Decision

The canonical MyBee expense lineage is:

```text
Project
  -> BusinessProposal revision
  -> BUSINESS_FORMAL final approval
  -> ApprovedDocumentEnvelope
  -> SpendExecution
  -> EvidencePackage / external evidence identities
  -> VoucherCandidate revision
  -> ACCOUNTING_POSTING approval
  -> PostedJournal header and lines
  -> direct or allocated Project P&L projection
```

Approval, execution, evidence, accounting recognition, and management
allocation are distinct facts. No stage may impersonate another stage.

In particular:

- proposal approval grants authority and an amount ceiling; it is not actual
  expense;
- spend execution records that value was incurred or committed under the
  approval; it is not a PostedJournal;
- evidence proves the external transaction; it is not accounting approval;
- VoucherCandidate review prepares accounting semantics; it is not GL truth;
- PostedJournal is immutable accounting actual;
- management allocation changes Project attribution without duplicating the GL
  total.

## 3. Source-Backed Current State

### 3.1 Reusable authorities

The repository already provides:

- Project application, registration code, lifecycle, company binding,
  membership, and Project-Code OA entitlement;
- EOS-owned `BusinessProposal` aggregate and immutable revisions;
- amount-tiered `BUSINESS_FORMAL` approval and immutable
  `ApprovedDocumentEnvelope`;
- approved amount, currency, validity, Project scope, attachment manifest, and
  content hashes;
- VoucherCandidate aggregate, immutable revisions and lines, review, return,
  resubmission, and accounting SoD;
- atomic Posting of approval acceptance, Journal header/lines, candidate state,
  idempotency receipt, approved-document consumption, and outbox;
- immutable `eos_journal_header` and `eos_journal_line` with mandatory Project
  attribution;
- owner-private attachment/object storage with hash, size, and opaque storage
  references;
- Project P&L projection for direct expense, management allocation, labor, and
  material commitment/consumption facts;
- generalized wait/event, Product Coordinator, WC approval, and AE owner-result
  publication boundaries.

These remain canonical and must be reused.

### 3.2 Confirmed gaps

The source audit confirms:

- `eos_approved_document_consumption` is a final `COMMITTED` Posting ledger;
  `candidate_revision_id` and `posted_journal_id` are mandatory;
- there is no durable EOS aggregate for an expense incurred after proposal
  approval but before VoucherCandidate creation or Posting;
- approval allowance can be queried and atomically consumed, but pre-Posting
  reservation, cancellation, evidence completion, and unposted execution are
  not represented;
- BusinessProposal, electronic-approval document, and VoucherCandidate use UUID
  identity without one admitted user-facing business-number profile;
- `journal_no` exists, but its sequence is period-scoped while its current
  display format omits company and period identity;
- AE sometimes projects `journal_no` as `voucher_number`, which blurs draft
  voucher and PostedJournal semantics;
- proposal and electronic-approval lists use titles, Project Codes, states,
  and revisions but expose no canonical document number;
- approval diagnostics can still expose Candidate UUID as the primary lineage
  clue;
- no one contract proves `proposal -> execution -> evidence -> voucher ->
  journal` completeness and conservation.

## 4. Document-Class Boundary

### 4.1 Amount-bearing BusinessProposal

Every new MyBee amount-bearing `BusinessProposal` must be Project scoped.

- `PROJECT` requires exactly one active Project Code.
- `PROJECT_SET` requires one or more active Project Codes with deterministic,
  non-duplicated scope.
- the Projects must be valid for the proposal's LegalEntity and effective date;
- new MyBee spend proposals must not use `COMPANY` scope as a Project-less
  shortcut;
- historical or compatibility `COMPANY` records remain readable but cannot be
  used to weaken new-write admission;
- Project UUID remains the internal FK and Project Code remains the
  user-facing identity.

### 4.2 Non-financial electronic-approval documents

The W80-CA00J boundary remains unchanged. Leave, attendance, certificate,
seal, access-card, and other non-financial forms may have optional or forbidden
Project attribution according to their catalog definition. They do not create
spend authority merely because they use the same electronic-approval shell.

### 4.3 Project-set proposals

A Project-set proposal may authorize several Projects, but each SpendExecution
allocation and every VoucherCandidate/Journal line must resolve an exact
Project Code and amount. A Project set is not permission to store an ambiguous
header-only Project attribution.

## 5. Canonical Aggregate Ownership

| Fact | SoR | Mutable before terminal | Key responsibility |
| --- | --- | --- | --- |
| Project and Project Code | EOS Project | lifecycle controlled | Business scope and user identity |
| BusinessProposal | EOS proposal aggregate | DRAFT revisions only | Requested purpose, amount, Projects, approval line |
| ApprovedDocumentEnvelope | EOS approved document | no | Final business authority and allowance |
| SpendExecution | EOS spend execution aggregate | controlled state transitions | Actual approved-spend occurrence before accounting |
| Evidence metadata/link | EOS execution evidence boundary | append/correct before voucher lock | Receipt/tax-invoice identity and content lineage |
| Evidence bytes | Existing private object storage | immutable object | Owner-private payload and integrity |
| VoucherCandidate | EOS candidate aggregate | immutable revisions | Reviewed accounting draft |
| Accounting approval | WC proof plus EOS acceptance | no after terminal | Fresh SoD and posting authority |
| PostedJournal | EOS Journal | insert only | Accounting actual |
| Project P&L | EOS rebuildable projection | derived | Actual, commitment, pending, and allocation views |

AE owns user interaction and protected projection. WC owns approval workflow.
OA owns authorization. Neither AE nor WC becomes a second spend, voucher, or
Journal source of truth.

## 6. SpendExecution Boundary

### 6.1 Minimum identity

A durable SpendExecution must bind at least:

- tenant and LegalEntity;
- one ApprovedDocumentEnvelope and its immutable approval hash;
- one or more admitted Project allocations from the approved Project scope;
- execution date and original currency;
- executed amount and Project allocation amounts;
- requester/recorder authority and immutable creation lineage;
- status, version, semantic hash, and replay identity;
- optional supplier, employee-expense, card, purchase, contract, or other
  source references;
- zero or more evidence links;
- zero or more bounded VoucherCandidate bindings;
- final PostedJournal linkage when accounting recognition completes.

### 6.2 Lifecycle

The minimum lifecycle is:

```text
DRAFT
  -> RECORDED
  -> EVIDENCE_READY
  -> VOUCHER_LINKED
  -> POSTED

DRAFT or RECORDED -> CANCELLED
```

`RECORDED` reserves the approved allowance under transaction lock. A DRAFT does
not consume allowance. `CANCELLED` releases only an unposted reservation.
`POSTED` is terminal and resolves to the immutable PostedJournal. Correction
after Posting uses reversal/adjustment contracts and never mutates the original
execution or Journal.

If implementation proves that one additional intermediate state is required,
the state-machine decision must stop for amendment rather than infer state from
nullable columns.

### 6.3 Amount conservation

For an ApprovedDocumentEnvelope and currency:

```text
active_execution_amount <= approved_amount
posted_amount <= active_execution_amount
available_amount = approved_amount - active_execution_amount
unposted_execution_amount = active_execution_amount - posted_amount
```

Project allocations for one execution must exactly equal its execution amount.
Voucher bindings must conserve the bound execution amount. Exact replay returns
the same execution; semantic mismatch under the same identity fails closed.

Partial execution and multiple invoices are allowed. Exceeding the approved
amount requires a new or amended approval authority; it cannot be accepted as
a VoucherCandidate-only adjustment.

## 7. Evidence Boundary

Evidence consists of two layers:

1. immutable private payload in the admitted filesystem/RustFS-compatible
   object-storage boundary; and
2. EOS metadata and lineage containing hash, size, opaque object reference,
   evidence type, issuer/source identity, external document number, issue date,
   amount/currency when applicable, and attachment ownership.

Receipt, tax-invoice, card, and supplier document numbers are external
identities. They must be preserved and must not be replaced by an internal
business number. Duplicate protection uses a normalized source fingerprint
within tenant and LegalEntity scope plus payload integrity; filename alone is
never an identity.

An evidence object may be attached before VoucherCandidate creation. It cannot
be silently rebound across tenants, companies, envelopes, or executions.
Malware scanning, retention, and object lifecycle reuse the existing private
attachment boundaries.

## 8. Voucher and Posting Boundary

- VoucherCandidate is created only from admitted SpendExecution and evidence
  lineage, except for separately admitted payroll, material, reversal, closing,
  or system-generated accounting sources.
- Each candidate line has one exact Project ID and Project Code.
- Candidate revision preserves execution/evidence binding amounts and hashes.
- Returning an accounting approval creates a new candidate revision and wait;
  it does not create a second execution.
- Posting atomically commits fresh accounting acceptance, Journal header/lines,
  final approved-document consumption, candidate state, execution-voucher
  binding, execution terminal projection, idempotency result, and outbox.
- `eos_approved_document_consumption` remains the immutable final Posting
  consumption ledger. It is not converted into a mutable reservation table.
- UNKNOWN commit state is reconciled by authoritative EOS state; retry cannot
  create a second Journal, consumption, or execution terminal transition.

## 9. Project P&L Semantics

Project P&L must expose distinct accounting meanings:

| Measure | Source | Actual P&L |
| --- | --- | --- |
| Approved amount | ApprovedDocumentEnvelope | No |
| Available approval | Approved amount less active executions | No |
| Executed but unposted | SpendExecution less Posted bindings | No |
| Direct actual | PostedJournal Project lines | Yes |
| Allocated actual | Committed management-allocation lines | Yes, without duplicating source total |
| Labor actual | Payroll evidence and committed Project allocation | Yes |
| Material commitment | Purchase/receipt attribution | Outlook only |
| Material actual | Confirmed consumption/release | Yes |

Approved, committed, executed, pending, posted, allocated, unallocated, and
reversed values must not be collapsed into one amount. Project P&L actual is
derived from immutable PostedJournal and admitted allocation facts, not from
proposal approval or evidence upload.

## 10. Business Number Identity Classes

This amendment requires, but does not yet choose the final textual format for,
the following immutable user-facing identities:

| Identity | Issuance boundary | Revision behavior |
| --- | --- | --- |
| `proposal_no` | First durable amount-bearing proposal DRAFT | Stable across revisions and approval |
| `spend_execution_no` | Transition to durable RECORDED | Stable through evidence, voucher, and Posting |
| `voucher_no` | First durable VoucherCandidate | Stable across correction revisions |
| `journal_no` | Atomic successful Posting | Immutable and never reused |

External evidence numbers remain separate. Internal UUIDs remain canonical FKs
and idempotency identities but are not normal user-facing business numbers.

The subsequent numbering design must decide:

- tenant and LegalEntity numbering code, with explicit bounded length;
- type discriminator;
- calendar year versus fiscal year and accounting-period representation;
- reset scope and sequence width;
- counter locking, gaps, rollback, and exhaustion policy;
- compatibility and backfill for existing UUID-only records;
- display, search, API, export, event, and audit requirements;
- prevention of `journal_no` collision across accounting periods;
- retirement of `voucher_number` aliases that actually contain `journal_no`.

No implementation may derive a number by slicing arbitrary `tenant_id` or
`company_code` text.

## 11. Authorization and SoD

- proposal create/submit requires active Project membership and proposal
  authority;
- business approver cannot approve their own proposal under the default policy;
- execution recording requires fresh spend-execution authority and Project
  scope;
- evidence upload/read is tenant-, owner-, company-, and execution-scoped;
- voucher preparer cannot grant accounting approval to their own candidate;
- accounting approver authority is revalidated immediately before Posting;
- Project membership alone does not grant accounting approval, payroll detail,
  supplier privacy, or cross-Project evidence access;
- all service calls use signed service trust and the browser never supplies
  authoritative tenant/subject scope.

Exceptional self-approval, emergency spending, or after-the-fact approval is
outside this amendment and requires a separately admitted policy with explicit
audit evidence.

## 12. Transaction and Recovery Rules

- Proposal approval and SpendExecution recording are separate EOS
  transactions with hash-bound authority lineage.
- SpendExecution reservation serializes on the ApprovedDocumentEnvelope.
- Evidence persistence is restart-safe; object upload and EOS metadata use an
  admitted finalize/reconcile protocol rather than distributed ACID.
- Voucher creation binds only authoritative execution/evidence projections.
- Posting retains the existing single-EOS-transaction accounting invariant.
- Cross-service WC/OA/AE delivery uses outbox/inbox and generalized wait/event
  replay; no distributed transaction is introduced.
- crash after reservation, evidence upload, voucher binding, write request,
  commit, outbox publication, or ACK loss must have a deterministic recovery
  result.
- cancellation cannot release allowance after any successful Posting binding.

## 13. Compatibility and Migration

- Existing BusinessProposal, ApprovedDocumentEnvelope, VoucherCandidate,
  consumption, Journal, allocation, and P&L rows remain authoritative.
- Existing UUID identities and API routes remain valid.
- Historical direct proposal-to-voucher records remain readable and are marked
  as legacy lineage; they are not fabricated into SpendExecution facts without
  deterministic evidence.
- New product writes use the complete lineage after cutover.
- The compatibility adapter is read/replay-only and has an explicit retirement
  gate; it cannot become a permanent alternate write path.
- Existing non-financial electronic-approval documents remain outside the spend
  lineage unless a later domain contract explicitly creates financial
  authority.
- Current `journal_no` values remain immutable. Collision-safe numbering applies
  prospectively or through an explicitly approved migration strategy.

## 14. Planned Implementation Slices

### W80-CA00L.1: Source Inventory and Canonical Lineage Contract

- reconcile proposal, envelope, consumption, candidate, Journal, evidence, and
  P&L source contracts;
- freeze legacy and new-write paths;
- prove the exact current multi-period `journal_no` risk.

### W80-CA00L.2: Business Identifier Profile and Atomic Counter Foundation

- freeze tenant/LegalEntity numbering codes and all four number formats;
- implement atomic, replay-safe counters and uniqueness contracts;
- define backfill, exhaustion, and reset policies.

### W80-CA00L.3: Project-Scoped Proposal Admission and Proposal Number

- require Project or Project-set scope for new amount-bearing proposals;
- issue and project immutable `proposal_no`;
- preserve historical COMPANY-scope compatibility reads.

### W80-CA00L.4: SpendExecution and Evidence Persistence

- implement durable lifecycle, allowance reservation/release, Project amount
  conservation, evidence metadata, object reference, and
  `spend_execution_no`;
- verify partial execution, cancellation, duplicate evidence, and restart.

### W80-CA00L.5: Voucher Number and Execution Binding

- issue immutable `voucher_no` at first durable candidate;
- bind candidate revisions to execution/evidence amounts without duplication;
- preserve correction/re-entry and accounting SoD.

### W80-CA00L.6: Journal Numbering and Atomic Posting Integration

- replace the collision-prone display-number derivation;
- issue immutable `journal_no` inside Posting;
- atomically finalize execution, final consumption, candidate, Journal, and
  outbox lineage.

### W80-CA00L.7: Project P&L and User Projection

- expose approval, available, executed-unposted, posted, allocated, and
  unallocated measures separately;
- add business-number search and lineage to AE Web without exposing UUIDs as
  normal user identity.

### W80-CA00L.8: Protected PostgreSQL, Playwright, Recovery, and Full Gate

- run actual EOS/OA/WC/AE PostgreSQL journeys for partial execution, evidence,
  correction, Posting, replay, restart, and zero residue;
- capture authenticated user-facing evidence;
- run Repository Full Gate and publish As-Built closure.

Remote generation, embedding, and reranking providers are not required for the
core domain and numbering Slices. A live IA journey is required only if the
installed natural-language product entry is included in final acceptance.

## 15. Acceptance Matrix

| Requirement | Acceptance |
| --- | --- |
| Project scope | Every new amount-bearing proposal has at least one valid Project Code |
| Approval distinction | Approval grants authority but never creates actual P&L |
| Durable execution | Expense can be represented before evidence and Posting |
| Allowance conservation | Active executions never exceed approved amount |
| Partial execution | One approval supports multiple bounded executions and vouchers |
| Evidence integrity | External identity and private payload hash are immutable and duplicate-safe |
| Voucher review | Candidate revisions preserve exact execution/evidence lineage |
| Accounting SoD | Preparer and approver separation remains fail-closed |
| Immutable actual | PostedJournal remains insert-only and exact-replay safe |
| Number chain | Proposal, execution, voucher, and Journal each have immutable business identity |
| P&L semantics | Commitment, pending execution, actual, and allocation are not double counted |
| Recovery | Restart, replay, UNKNOWN, outbox ACK loss, and cancellation are deterministic |
| Compatibility | Existing records and UUID APIs remain readable without a second write path |
| Operations | Actual PostgreSQL, Playwright, zero residue, and Repository Full Gate pass |

## 16. Non-Goals

This amendment does not:

- implement procurement purchase orders, warehouse receipt, payment treasury,
  payroll calculation, tax filing, or full accounts payable;
- make every non-financial electronic-approval document Project mandatory;
- treat proposal approval or evidence upload as actual P&L;
- permit Project-less amount-bearing MyBee business proposals;
- replace external receipt or tax-invoice numbers with internal numbers;
- mutate PostedJournal or final consumption records;
- allow browser-side authority or amount reconciliation;
- invent model-generated account, Project, amount, allocation, or approval
  authority;
- create a second approval engine, queue, Project SoR, or P&L ledger.

## 17. Stop Conditions

Implementation must stop and request a decision when:

- a new amount-bearing proposal cannot resolve at least one active Project;
- the spend execution cannot be represented without mutating final Posting
  consumption history;
- proposal, execution, voucher, or Journal numbers would reuse a value or depend
  on an arbitrary string slice;
- monthly/period sequence reset can collide with an existing `journal_no`;
- one evidence identity could be consumed twice;
- allowance release after Posting becomes possible;
- Project allocations do not conserve the execution or voucher amount;
- actual P&L would include approval, unposted execution, or material commitment
  as Posted actual;
- compatibility requires fabricating historical execution facts;
- a new write path bypasses EOS, fresh OA authority, WC SoD, or existing
  idempotency/recovery controls;
- protected PostgreSQL, Playwright, or Repository coverage falls below the
  exact-head baseline.

## 18. Closure Contract

W80-CA00L closes only when the repository proves that:

1. all new amount-bearing MyBee proposals are Project or Project-set scoped;
2. proposal approval, spend execution, evidence, voucher review, accounting
   approval, Posting, and P&L are separate authoritative facts;
3. partial execution and cancellation conserve approved allowance under
   concurrency;
4. evidence bytes and metadata remain private, immutable, and duplicate-safe;
5. VoucherCandidate revisions bind exact execution/evidence amounts;
6. Posting atomically finalizes the admitted lineage without duplicate Journal
   or consumption;
7. `proposal_no`, `spend_execution_no`, `voucher_no`, and `journal_no` are
   immutable, collision-safe, searchable, and user-facing;
8. internal UUIDs remain opaque FKs and existing UUID APIs remain compatible;
9. Project P&L distinguishes approved, available, executed-unposted, posted,
   allocated, and unallocated amounts without double counting;
10. actual PostgreSQL, authenticated Playwright, restart/replay/UNKNOWN, zero
    residue, and Repository Full Gate pass exact head.

Until these conditions are met, the current direct proposal-to-Posting path is
accepted only as the existing compatibility baseline and must not be presented
as the complete operational expense lifecycle.

## 19. Final As-Built Decision

W80-CA00L.1 through W80-CA00L.8 are complete. The implementation now provides
the admitted Project-scoped proposal, spend execution, evidence, voucher,
Posting, business-number, and Project P&L lineage without replacing internal
UUID foreign keys or creating a second accounting source of truth.

The closure used actual EOS, OA, WC, and AE PostgreSQL test databases,
authenticated Chromium evidence, recovery and replay checks, and an exact-head
Repository Full Gate with exactly two parallel owner lanes. The final evidence,
coverage values, warning inventory, and compatibility reconciliations are
recorded in the linked As-Built document.
