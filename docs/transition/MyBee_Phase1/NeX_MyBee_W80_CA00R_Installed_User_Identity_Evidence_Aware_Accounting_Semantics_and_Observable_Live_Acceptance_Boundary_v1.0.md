# NeX MyBee W80-CA00R Installed User Identity, Evidence-Aware Accounting Semantics, and Observable Live Acceptance Boundary v1.0

**Status:** CLOSED

**Predecessor:** W80-CA00Q

**Boundary:** installed OA/EOS user identity reconciliation -> OA-to-AE browser
session identity projection -> typed expense accounting semantics -> authoritative
Account proposal and user revision -> opt-in headed Playwright -> protected dinner
and taxi live acceptance

## 1. Purpose

W80-CA00Q proved a product-grade, stateful MyBee journey, but the resulting
evidence exposed three installed-product gaps:

1. the protected profile carries the requested Korean employee names while
   older installed OA/EOS records may retain prior aliases;
2. the browser session header renders only the login account because the OA
   display-name projection is not propagated through AE to Web;
3. the historical M1 minimum accounting profile applies one fixed Other
   Expense / foreign Accounts Payable pair to semantically different expense
   claims.

The same acceptance currently runs Playwright headless, which makes the
journey observable only through retained screenshots. This amendment closes
those gaps without introducing direct database mutation, scenario-specific
branches, or test-only business authority.

## 2. Productization Decisions

### 2.1 Installed user identity reconciliation

- OA remains the identity and display-name authority for browser sessions.
- EOS remains the Employee Directory business-profile authority.
- Employee number is the login account; localized display name is a separate
  projection and cannot replace the stable subject identity.
- Existing installed records are reconciled through authenticated product
  update APIs with expected-version and idempotency protection.
- Direct SQL updates, delete/recreate, profile-specific database fixtures, and
  report-carried private contact values are prohibited.
- OA and EOS must converge on the same employee number and display name before
  the Slice is accepted.

### 2.2 Browser identity projection

- OA issues a bounded browser-session subject projection containing only the
  stable subject reference and display name needed by the user interface.
- AE validates and forwards that projection without inventing or caching an
  independent identity.
- AE Web renders `account(display name)`, for example
  `41063541(\uc7a5\uc218\ube48)`.
- Contact data, organization detail, credentials, and private OA metadata are
  never added to the browser-session contract.
- Anonymous, expired, revoked, and legacy mock sessions remain compatible.

### 2.3 Evidence-aware accounting semantics

Automatic Account selection uses a typed, versioned policy input:

```text
expense purpose
settlement method
transaction currency
admitted evidence kinds
effective date
```

The policy returns semantic Account keys, not Account UUIDs. EOS resolves the
keys against the active Company COA, Accounting Period, currency, and policy
authority. The initial admitted mappings include:

| Expense purpose | Settlement method | Debit semantic key | Credit semantic key |
| --- | --- | --- | --- |
| EMPLOYEE_MEAL | CORPORATE_CARD | MB-COA-SGA-EMPLOYEE-BENEFIT | MB-COA-OTHER-PAYABLES |
| TRANSPORTATION | PERSONAL_REIMBURSEMENT | MB-COA-SGA-TRAVEL | MB-COA-OTHER-PAYABLES |

These are data-driven policy rows, not Tenant, Project, counterparty, or live
scenario conditionals. Unsupported or ambiguous combinations fail closed and
request user review instead of silently using a generic Account.

Receipt or evidence metadata may confirm a proposed policy, but filenames,
OCR text, model output, or test fixture aliases are never Account authority.

### 2.4 Review and revision

- Automatic selection creates a proposal only.
- The requester reviews the VoucherCandidate and may change Accounts through
  the existing immutable Candidate revision contract before submission.
- The accounting approver may apply only the already admitted Account-only
  correction contract; amount mutation remains prohibited.
- Posting always uses the latest explicitly submitted revision and its exact
  Account/evidence lineage.

### 2.5 Observable Playwright

- CI, Slice Gate, Checkpoint, and Repository Full Gate remain headless by
  default.
- A protected opt-in environment setting enables a headed Chromium window for
  operator observation without changing assertions or product behavior.
- Optional bounded `slowMo` is observation-only and is not used to hide race
  conditions or extend product timeouts.
- Headed and headless runs retain the same numbered screenshot, report, and
  zero-residue contracts.

## 3. Slice Plan

### W80-CA00R.1: Installed OA/EOS User Name Reconciliation

Add versioned EOS Employee Directory update, compose it with the existing OA
Tenant-user update, reconcile the protected profile through AE product APIs,
and prove replay, conflict, authorization, and privacy behavior.

**As-Built:** CLOSED on 2026-12-10. OA now exposes the protected current-user
revision, EOS exposes masked single-profile read and optimistic-version
display-name update, and AE forwards both contracts. TEST_MYBEE_001 reconciles
the protected Korean display names through product APIs and records only
bounded operation outcomes. Focused Python, JavaScript, and TypeScript
verification passed; actual installed PostgreSQL replay is retained for `.6`.

### W80-CA00R.2: OA-to-AE-to-Web Display-Name Session Contract

Propagate the bounded OA display-name projection through browser session issue
and introspection, admit it in AE Web, and render `account(display name)` across
login, refresh, logout, expiration, and revocation.

**As-Built:** CLOSED on 2026-12-10. OA persists only the bounded subject display
name in existing session metadata and refreshes it from the current membership
snapshot during read/introspection; no migration was required. The browser
contract admits the optional projection, AE Web validates it, and the installed
shell renders `account(display name)` while retaining the account-only fallback
for legacy/mock sessions. Contract-tree, OA/AE session, Web, and TypeScript
verification passed.

### W80-CA00R.3: Evidence-Aware Semantic Account Policy

Introduce the versioned typed policy, register approved semantic mappings,
resolve the selected keys through EOS authority, retain a legacy compatibility
path only for historical replay, and reject unsupported combinations.

**As-Built:** CLOSED on 2026-12-10. A data-driven policy now maps typed expense
purpose, settlement method, currency, and admitted evidence kind to semantic
Account keys; EOS remains the Company COA authority. New requests require all
typed fields and fail closed for partial or unsupported combinations, while
the old pair is available only through explicit historical replay. Prompt v17,
transaction-preparation adapter v1.4.0, Product coordinator registry v6, and
activation/rollback v8 form the immutable installed release. Focused,
contract, packaging, and canonical AE Slice Gate verification passed with
statement `96.34%` and branch `94.27%`.

### W80-CA00R.4: Automatic Proposal and Immutable User Revision

Connect the admitted policy to transaction preparation and VoucherCandidate
creation, retain requester Account editing and accounting Account-only
correction, and prove latest-revision posting and replay behavior.

**As-Built:** CLOSED on 2026-12-10. Transaction-preparation checkpoints now
bind the immutable semantic policy, selected rule, Account pair, and
domain-separated selection hash. Drift from the EOS-resolved Account authority
fails before Candidate creation. The existing EOS requester facade appends an
immutable Candidate revision for user Account changes, preserves the automatic
proposal, and submits only the exact latest revision/hash. Focused regression
and actual `nex_eos_test` revision/replay/zero-residue smoke passed without a
new queue, table, or scenario-specific branch.

### W80-CA00R.5: Opt-In Headed Playwright Profile

Add headed and bounded slow-motion options to the shared MyBee Playwright
launcher while preserving headless defaults, assertions, numbered screenshots,
and report metadata.

**As-Built:** CLOSED on 2026-12-10. The shared installed MyBee launcher now
admits headed observation only through `NEX_MYBEE_PLAYWRIGHT_HEADED=1` and
admits `NEX_MYBEE_PLAYWRIGHT_SLOW_MO_MS` only in headed mode with a strict
`0..2000 ms` bound. Invalid profiles fail before browser launch. Headless
remains the default for every Gate, and protected evidence records only the
non-sensitive browser mode and slow-motion value without changing product
timeouts, assertions, screenshots, reports, or cleanup behavior.

### W80-CA00R.6: Protected Dinner and Taxi Acceptance

Run actual OA, AE, WC, EOS PostgreSQL and installed Web acceptance. Reconcile
the requested Korean names, verify the header identity, prove the dinner and
taxi Account mappings, revise one draft through the product UI, observe the
headed browser when enabled, and verify restart, replay, cross-Tenant denial,
duplicate prevention, and zero residue.

**As-Built:** CLOSED on 2026-12-10. The exact-head installed acceptance used
all eight test PostgreSQL databases, the complete nine-image canonical release
set, headed Playwright, and the live `Qwen3.8-Flash-Next` generation route at
immutable revision `hf:fc694b54fb0174e0913e6adf86691ef85a4ead47`.

Before the passing run, the acceptance exposed and closed an exact checkpoint
contract drift: transaction preparation emitted the required
`account_semantic_selection`, while plan materialization still admitted only
the older field set. Materialization now validates the policy, rule, selected
semantic keys, authority match, and domain-separated selection hash without a
scenario-specific branch.

Dinner selected employee-benefit expense / other payables and night taxi
selected travel expense / other payables. Both independent journeys completed
business approval, spend evidence, immutable Candidate correction, accounting
approval, NSL WRITE, Journal posting, and IA result publication. Restart,
exact replay, duplicate prevention, and zero residue passed. The retained
Playwright set contains 62 hash-bound screens numbered `001..062`; the
canonical receipt is
`reports/deployment/mybee-w80-ca00r6-protected-acceptance-receipt.json`.

## 4. Acceptance Invariants

W80-CA00R closes only when all of the following hold:

1. the requested Korean names converge in OA and EOS through product APIs;
2. browser identity is sourced from OA and rendered as `account(display name)`;
3. dinner and taxi use different, semantically correct expense Accounts;
4. foreign Accounts Payable is not selected for the admitted KRW cases;
5. unsupported semantic combinations fail closed;
6. requester review and immutable revision remain available;
7. headed mode is opt-in and headless Gate behavior is unchanged;
8. no Tenant, Project, employee, counterparty, amount, or scenario fixture is
   embedded in product policy code;
9. focused unit/regression and actual PostgreSQL acceptance pass;
10. protected live evidence uses numbered screenshots and contains no secrets.

## 5. Non-Goals

- receipt OCR or tax-document interpretation;
- a complete corporate-card subledger;
- automatic creation of unapproved COA leaves;
- direct correction of historical PostedJournal rows;
- changing Gate defaults to headed execution;
- adding a second identity or Voucher queue.

