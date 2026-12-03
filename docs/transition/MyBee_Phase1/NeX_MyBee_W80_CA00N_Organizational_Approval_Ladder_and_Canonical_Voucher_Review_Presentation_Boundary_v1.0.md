# NeX MyBee W80-CA00N Organizational Approval Ladder and Canonical Voucher Review Presentation Boundary v1.0

**Status:** IMPLEMENTED / PROTECTED ACCEPTANCE COMPLETE

**Predecessor:** W80-CA00M.10A

**Boundary:** organization-aware proposal approval ladder -> Korean business-date
presentation -> canonical VoucherCandidate document -> account-only checker
correction -> user-safe approval projection

**Database migration:** None planned. Existing EOS organization, approval policy,
BusinessProposal, VoucherCandidate revision, accounting approval, WC decision,
and AE projection stores remain authoritative. Implementation must stop for a
storage decision if an account-only checker correction cannot retain immutable
before/after lineage with those existing records.

## 1. Purpose

The protected W80 live journeys proved proposal review, sequential business
approval, spend evidence, VoucherCandidate review, accounting approval, and
immutable Journal posting. The captured screens also exposed two remaining
product boundaries:

1. the displayed and enforced business approval route is not yet explicitly
   aligned with the organization's `PART_LEAD -> TEAM_LEAD -> GROUP_LEAD -> CEO`
   leadership ladder and the requester's own leadership level;
2. proposal and voucher screens still vary in date, money, accounting-line,
   summary, and technical-payload presentation.

This amendment closes those boundaries without adding a second approval engine,
mutating a submitted Candidate in place, or making the browser an accounting or
organization authority.

Internationalized business terminology for Korean, English, Japanese, Chinese,
and Vietnamese is explicitly outside this amendment. This amendment uses the
current Korean product vocabulary and keeps display labels separate from stable
wire identities so localization can be designed independently.

## 2. Canonical Ownership

| Concern | Owner | Rule |
| --- | --- | --- |
| Organization, membership, and effective roles | OA/EOS organization authority | Fresh, Tenant-scoped authority; no browser inference |
| Amount/risk approval ceiling | EOS approval policy | Policy selects the highest required stage |
| Requester-relative route | EOS | Remove the requester level and every lower level; preserve only ordered higher stages |
| Human decisions | WC | Immutable sequential decision evidence |
| Proposal and VoucherCandidate revision | EOS | Append-only business/accounting SoR |
| Account catalog and account validity | EOS | Effective company/date/currency authority |
| User-facing projection | AE API | Typed, bounded composition from authoritative references |
| Form and document rendering | AE Web | Presentation only |

## 3. Organizational Approval Ladder

### 3.1 Canonical order

The ordinary business-proposal leadership ladder is:

```text
PART_LEAD -> TEAM_LEAD -> GROUP_LEAD -> CEO
```

`CEO` is the maximum ordinary business-proposal stage. Platform roles such as
`CHAIRMAN` are not silently admitted into this ladder. A future board or
executive self-originated process requires a separate policy decision.

The requester is displayed as the originator but is not an approval stage. The
requester may never approve the requester's own proposal.

### 3.2 Requester-relative route

EOS combines two independent facts:

1. the active amount/risk policy supplies the ordered route up to the required
   maximum stage;
2. fresh requester authority supplies the requester's highest active leadership
   position, if any.

The executable route keeps only stages above the requester's position. Examples:

| Requester | Policy route | Executable route |
| --- | --- | --- |
| Employee | PART, TEAM, GROUP | PART, TEAM, GROUP |
| PART_LEAD | PART, TEAM, GROUP | TEAM, GROUP |
| TEAM_LEAD | PART, TEAM, GROUP, CEO | GROUP, CEO |
| GROUP_LEAD | TEAM, GROUP, CEO | CEO |

An organization without a PART does not fabricate a PART approver. Missing
optional lower levels may be skipped only when fresh organization authority
proves that the level is absent for the applicable scope. Missing mandatory
upper authority fails closed.

An empty route is never converted into self-approval. It requires an explicit
exception policy and is rejected until that policy exists.

### 3.3 Evidence and replay

The approval preview and selected line bind:

- the policy and policy hash;
- requester membership/authority revision and hash;
- requester leadership level;
- the derived executable route;
- fresh candidate authority for every retained stage.

Role changes, policy changes, stale previews, duplicate stages, unordered
stages, self-selection, and cross-Tenant candidates fail closed. Replay returns
the same route only while all bound hashes remain exact.

## 4. Proposal Presentation

Proposal review uses a stable visual order:

1. document identity and state;
2. approval route and selected approvers;
3. title across the available width;
4. requested amount, currency, and valid-until date in one coherent field row;
5. purpose, justification, Project, and attachments;
6. revision and explicit submission actions.

Business date values remain ISO `YYYY-MM-DD` in APIs and persistence. Korean UI
display is `YYYY/MM/DD`. The browser must not expose an uncontrolled locale
placeholder such as `mm/dd/yyyy` as the product format.

Technical decimal/storage hints must not repeat below every field. One bounded
form-level explanation may be shown where it helps the user.

## 5. Canonical Voucher Document

Workspace results, VoucherCandidate review/edit, accounting approval, and
related NSL WRITE review consume one canonical accounting-document projection.
The projection contains:

- Voucher and revision identity;
- Project Code and approved proposal/spend/evidence lineage;
- company, recognition date, and one document currency;
- ordered lines with debit/credit direction, account name, account code,
  description, and amount;
- debit total, credit total, and balance status;
- requester, current approval stage, and state.

For a single-currency voucher, currency is displayed once in the document
header. Debit, credit, and total cells show amounts without repeating the
currency prefix. If a future contract admits mixed-currency lines, each line
must carry an explicit currency and this presentation rule does not apply.

Debit and credit totals are mandatory at the bottom of every voucher-shaped
surface. Line order is canonical and cannot be regrouped differently per view.

## 6. Accounting Approver Account-Only Correction

An accounting approver may correct an account selection identified during
review, but may not mutate the submitted revision or an active approval case in
place. The approver first records a normal accounting rejection with a bounded
reason. That terminal WC decision creates the immutable EOS return event. A
dedicated EOS account-only correction command then:

1. require the currently assigned accounting approver and fresh OA authority;
2. bind the exact Candidate version, revision number, hash, and immutable
   rejection event;
3. require the correction actor to be the actor recorded by that rejection;
4. permit changes only to `account_code`/account identity;
5. preserve Project, company, recognition date, currency, line order,
   debit/credit amount, description, evidence hash, and source lineage exactly;
6. resolve every replacement account through the effective EOS account catalog;
7. append one new Candidate revision and preserve before/after account lineage;
8. return the Candidate to `DRAFT` and require the requester to review and
   explicitly resubmit the new exact revision into a new approval case;
9. make replay deterministic and conflicting concurrent corrections fail;
10. retain maker/checker SoD and Journal immutability.

The general requester revision command is not reused as an unrestricted checker
mutation. Amount changes remain requester correction work and require the
existing return/review/resubmission lifecycle.

## 7. Approval Projection Hygiene

Default approval detail must never render raw JSON, raw NSL payloads, plans,
hash-bound request bodies, service references, or internal exception text as a
business summary.

Accounting approvals render the canonical voucher document. Non-accounting
approvals render a typed user-facing summary. Authorized diagnostic references
may remain in a collapsed technical-details section, but raw business payloads
are excluded even there unless the existing restricted live-journey debug
contract explicitly admits them.

Unavailable authoritative data produces a bounded diagnostic and never a
best-effort reconstruction from title text or JSON serialization.

## 8. Slice Plan

### W80-CA00N.1: Organizational Approval Ladder Policy

- add requester-role authority lookup and immutable evidence;
- derive a requester-relative ordered route capped by EOS policy;
- prove employee, PART_LEAD, TEAM_LEAD, GROUP_LEAD, missing-level, stale, and
  self-approval branches.

### W80-CA00N.2: Proposal Layout and Korean Date/Money Presentation

- implement the canonical proposal field layout;
- add shared date-only formatting/parsing with `YYYY/MM/DD` display;
- remove repeated technical hints without changing wire money/date contracts.

### W80-CA00N.3: Shared Canonical Voucher Projection

- share one accounting document model and presentation across Workspace,
  Voucher review, and approval detail;
- show currency once, ordered lines, account name/code, and mandatory totals.

### W80-CA00N.4: Accounting Approver Account-Only Revision Contract

- add the protected account-only EOS command and AE facade;
- terminalize the rejected case, append a Candidate revision, require explicit
  requester resubmission, and prove immutable amount/Project/evidence fields
  plus replay and concurrency behavior.

### W80-CA00N.5: Approval Inbox Projection Hygiene

- remove raw JSON from default approval details;
- provide typed summaries and bounded unavailable diagnostics;
- preserve technical references only in the authorized collapsed section.

### W80-CA00N.6: PostgreSQL and Playwright Protected Acceptance

- run actual EOS/OA/WC/AE PostgreSQL migration and state smoke;
- prove requester-relative one-to-four-stage approval routes and SoD;
- prove account-only correction succeeds while amount correction is denied;
- capture authenticated proposal, voucher editor, accounting approval, NSL
  WRITE, rejection, replay, and restart screens;
- run the Repository Full Gate and record coverage and zero-residue evidence.

## 9. Acceptance Matrix

W80-CA00N closes only when the repository proves that:

1. the requester appears as originator and never as own approver;
2. employee, PART_LEAD, TEAM_LEAD, and GROUP_LEAD routes begin above the
   requester and stop at the policy-required stage;
3. CEO remains the ordinary maximum and absent mandatory authority fails closed;
4. API and database dates remain ISO while Korean screens use `YYYY/MM/DD`;
5. proposal fields and hints remain readable on desktop and mobile;
6. all voucher-shaped views share line order, account identity, currency, and
   total semantics;
7. single-currency rows do not repeat the currency prefix;
8. an assigned accounting approver can append an account-only correction;
9. the same approver cannot change debit, credit, Project, evidence, or currency;
10. the rejected case remains terminal and requester resubmission binds a new
    approval case to the new exact Candidate revision;
11. raw JSON is absent from default approval UI;
12. replay, restart, ACK loss, stale revision, cross-Tenant access, and SoD
    remain fail-closed;
13. existing business proposal, spend, accounting, Journal, WA, and P&L
    regressions remain green;
14. no locale-specific business term is introduced as a wire identity.

## 10. As-Built Closure

W80-CA00N.1 through W80-CA00N.6 are implemented. No database migration or
second approval queue was added. The implementation reuses EOS organization,
approval, account, Candidate revision, and business-operation persistence; WC
continues to own immutable human decisions; AE provides a signed facade and
bounded user projection.

The final evidence index is
[`mybee_phase1_w80_ca00n_organizational_approval_ladder_and_canonical_voucher_review_presentation_boundary.md`](../../slices/mybee_phase1_w80_ca00n_organizational_approval_ladder_and_canonical_voucher_review_presentation_boundary.md).

## 11. Corrective Installed Projection Closure

The original CA00N acceptance used current source for focused browser evidence,
but the later W80-CA00M.10 installed journey reused an older OCI release set and
exposed additional installed-projection gaps. W80-CA00N.6A therefore closes the
EOS-to-WC-to-AE display summary, proposal field geometry, Korean date
presentation, access-history pagination, canonical Workspace voucher table,
and screenshot focus integrity without adding a migration or a second read
model.

The corrective contract and evidence index is
[`mybee_phase1_w80_ca00n6a_installed_projection_and_layout_closure.md`](../../slices/mybee_phase1_w80_ca00n6a_installed_projection_and_layout_closure.md).

## 12. Proposal Review Context and Attachment Closure

W80-CA00N.6B closes the remaining gap between proposal authoring and approval
review. The authoring surface exposes the linked Project, accepts one
user-facing content field and owner-private attachments, and stops carrying two
independent purpose/justification inputs. EOS persists a bounded immutable
display snapshot with the exact submitted title, content, and attachment
references. WC exposes the admitted title and request time, while AE resolves
the detail and streams attachment bytes only after current gate authorization.

The closure reuses the existing AE private attachment batch and WC human gate.
It adds no queue or attachment table. Migration
`2560_eos_document_signoff_review_display.sql` only extends the existing EOS
document signoff context with its immutable review snapshot.

The corrective contract and evidence index is
[`mybee_phase1_w80_ca00n6b_proposal_review_context_and_attachment_presentation_closure.md`](../../slices/mybee_phase1_w80_ca00n6b_proposal_review_context_and_attachment_presentation_closure.md).
