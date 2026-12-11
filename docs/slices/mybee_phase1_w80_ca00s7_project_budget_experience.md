# W80-CA00S.7 AE Web, IA, and Project Budget Experience

## Status

- State: CLOSED
- Date: 2026-12-11
- Database migration: none
- Remote provider: not required
- Next Slice: `W80-CA00S.8`

## Product Boundary

This Slice exposes the authoritative EOS annual Project Budget lifecycle through
one owner-scoped AE facade and one Project menu experience. The browser supplies
business input only. Tenant, requester, authorized Company, current Budget Book,
request identity, revision identity, and current submission authority are
derived or revalidated by AE and EOS.

The facade provides:

- annual Budget Book and posting-policy visibility;
- `DIRECT`, `CHILDREN`, and `CONSOLIDATED` execution views;
- Project Code and Account code/name based Budget lines;
- owner request creation, revision, submission, and approval handoff routes; and
- fail-closed Company selection and stale revision rejection.

No browser service token, Tenant authority, requester identity, Budget Book ID,
request ID, revision ID, or revision hash becomes user-owned authority.

## Web Experience

The authenticated Project navigation now includes `Project 예산`. The page
shows the annual Book, `CHILD_ONLY` or `MOTHER_AND_CHILD` policy, partitioned
availability, approved/committed/posted/available amounts, and the owner's
current requests.

The editor supports initial Budget, increase, decrease, transfer, and policy
change amendments. Transfer uses one existing immutable source line and emits
balanced decrease/increase entries while keeping internal UUIDs out of the
screen. Submission always reloads the current authoritative request revision.

The Web client uses same-origin AE routes only. It neither calls EOS directly
nor emits service headers. Existing login, session expiry, navigation, and
role boundaries remain unchanged.

## Checkpoint #2 Evidence

The actual `nex_*_test` PostgreSQL databases were admitted at these heads with
no pending migration:

- AE: `2520_ae_spend_evidence_review_resume`;
- EOS: `2570_eos_budget_execution_projection`;
- WC: `1008_wc_accounting_approval_role_pool_claim`; and
- OA: `2560_oa_administrative_session_authority`.

The protected PostgreSQL matrix reused the `.4`, `.5`, and `.6` tests and
passed `3` tests, covering approval authority, commitment/concurrent control,
posting/replay, and projection rebuild. The authenticated Playwright smoke
proved the two posting policies, annual Book, Project/Account projection,
partitioned editing, transfer, owner request flow, hidden authority identifiers,
responsive layout, and authenticated-only access.

Numbered evidence:

- `reports/mybee/w80-ca00s7-budget/001-project-budget-desktop.png`;
- `reports/mybee/w80-ca00s7-budget/002-project-budget-mobile.png`; and
- `reports/mybee/w80-ca00s7-budget/playwright-evidence.json`.

## Verification

- AE facade focused tests: `10 passed`;
- AE Slice Gate: `7,662 passed`, `57 skipped`;
- AE statement coverage: `96.33%`;
- AE branch coverage: `94.24%`;
- AE product coverage: statement `96.88%`, branch `94.49%`;
- AE Web Node regression: `442 passed`;
- AE Web React regression: `246 passed` across `51` files;
- focused Project Budget Web tests: `7 passed`;
- authenticated Playwright Budget smoke: PASS, `2` numbered screenshots;
- actual AE/EOS/WC/OA migration admission: PASS, `0` newly applied;
- actual PostgreSQL protected Budget matrix: `3 passed`;
- TypeScript typecheck and production build: PASS;
- contract validation, transition audit, and product-dependency audit: PASS.

## Decision

W80-CA00S.7 is CLOSED. The user-facing Project Budget experience is an AE
projection over authoritative EOS state, not a second Budget system. `.8` owns
restart, ACK-loss, cross-Tenant, rebuild, zero-residue, and Repository Full Gate
closure.
