# W80-CA00Z-A.9H.4E Closed-Period Audit Read and Snapshot Admission

- Status: `CLOSED_INSTALLED_WITH_FULL_GATE_FALLBACK`.
- User approved after H.4D installed R11.
- Parent H.4/A.9: `NOT_GRANTED`; Stage B: `BLOCK`. No push.

## Boundary

1. A stored immutable month-close history read requires fresh current OA action,
   ACTIVE employee identity and current native company authority. Reuse EOS
   `attendance-context:resolve` and bind its company to the typed selector.
   The expired/retired source's old approval never becomes a present grant.
2. This read does not calculate attendance or reconstruct a historical roster.
   Keep existing strict active-source/history completeness for day/month
   calculation, preview, close and workforce/capacity consumption. Never catch
   a source refusal and turn it into an authorized read fallback.
3. Keep company-only history permissions, bounded dates/pagination, tenant and
   company isolation, expiration checks and `no-store`. No new API/schema,
   migration, table, queue, process or authority receipt is planned.
4. Reproduce the installed PostgreSQL `INTRANS` error before editing the shared
   database initialization. Inspect fresh/pooled connections and timeout
   persistence across rollback. Keep repeatable-read, read-only and the admitted
   statement timeout; never disable them or retry away the error.
5. Prefer a transaction-neutral shared connect-hook correction to EOS-specific
   rollback/commit workarounds. Initialization must not commit caller business
   work. Prove autocommit restoration on success/failure and actual concurrent
   PostgreSQL snapshots using SELECT-only probes.

## Verification Order

1. Preserve the actual PostgreSQL failing baseline; add regression before fix.
2. Focused current-context/audit-read refusal and immutable-source compatibility;
   real OA/EOS authority components for positive contract checks. Transport
   mocks are component-only, never installed acceptance.
3. Shared database unit/regression, actual PostgreSQL pool/timeout checks, HR
   Slice at 98% statement/96% branch and appropriate shared/EOS regression.
4. Validated-source commit, clean-source canonical OCI/Compose, the unchanged
   public H.4 independent review/day/month/restart/retirement journey and
   numbered Playwright evidence. No direct business DB mutation or manual ACK.
5. Fresh canonical two-lane `ca00i7` Full Gate with 300-second warm-up and original
   thresholds. No reuse of R4 partial/failed evidence as a new PASS. Stop and
   record new structural gaps; no fixture grants or immutable-lock weakening.

H.4D's three actual delivery ACKs remain verified; R11 remains overall FAIL.
H.4E does not implicitly close G, parent A.9, leave/effect/ACK-loss/DR acceptance.

## Implementation And Source Evidence

- HR close-history reads now take the existing current-context route before
  projection access, require the exact requested company and unexpired current
  authority, and do not consume a historical roster. Existing calculation,
  preview/close, workforce and historical-source completeness paths are intact.
- The shared connect hook configures statement timeout in a bounded autocommit
  section and restores the previous mode in `finally`. No business commit,
  rollback, isolation/read-only/timeout relaxation or new dependency is used.
- Before the correction, actual EOS PostgreSQL reproduces all three failures:
  fresh concurrent snapshot admission in INTRANS, timeout loss after rollback
  and timeout loss after cancellation/reuse. Keep the failed R1 receipt/log;
  credential-bearing URLs are redacted, with no result/assertion changes.
- After correction, those three cases pass (R2). Expand via canonical current
  test-target inventory to all nine owner databases/roles: 27 passed (R3),
  including concurrent fresh/reused read-only repeatable-read snapshots,
  reconnect, cancellation and normal pool reuse. SELECT-only; no table/schema
  creation or business mutation. Explicit opt-in receipts are separate from
  default unit skips.
- Focused source guards: 62 passed; owner/historical compatibility: 93 passed;
  final focused current-authority/database/context set: 86 passed. Positive
  authority uses real OA/EOS components and independent source approval;
  component transports are not signed installed evidence.
- HR Slice: 707 passed, 16 existing opt-in skips; statement 99.58%, branch
  98.34%, unchanged 98%/96% floors. Changed review module is 100%/100%; contract
  and product-dependency audits pass. `w80-ca00za9h4e-hr.coverage.json`.
- Shared runtime standalone Slice: **FAIL**, despite 2,229 passed/28 opt-in
  skips. Its whole-package coverage is 86.53%/82.25%, below unchanged 95%/94%.
  Do not call this gate PASS. Modules such as NSL bundles and semantic handoff
  require other owner tests; the previous R4 runtime-only owner aggregate was
  also below those floors (91.41%/87.01%), while its fresh combined shared scope
  was 98.44%/97.53%. These historical values are context, not current admission.
- Current changed DB module passes 95%/94% scoped checks at 97.93%/98.39% and
  the new initialization paths are covered. Use the existing Full Gate fallback
  with fresh data and an explicit shared-package scope check; never narrow or
  lower the standalone gate's thresholds or merge partial coverage into Full.
- Exact-once inventory passes for 2,131 files. Scoped Ruff/whitespace checks
  pass; shared database.py retains the same four pre-existing Ruff findings
  reproduced against HEAD, with no new finding in the changed hook.

Next at that source checkpoint: commit for clean-source OCI/installed validation, then the required
fresh Full Gate fallback. This commit is not a claim that the failed standalone
runtime gate or complete installed/parent acceptance has passed. No push.

## Final Installed And Repository Closure

- Executable/test source: `b7ff5c450a206d5edbcf075035b786c893a84be6`.
  Clean-source R12 OCI (ten images, twelve background/package checks), composed
  AE runtime and actual signed Compose all PASS. No immutable admission bytes,
  public API/schema, migration, table, queue or process are added.
- R12 admits nine isolated test DB identities and the existing 264 migrations.
  Public Tenant/organization/actors, independent historical-source review,
  schedule/source/catalog commands, 21 daily revisions with exact replay,
  month close and OA/AE/WC/EOS/HR restart recovery PASS.
- Normal approval, rejection and reviewed correction all receive real AE ACK:
  SELECT-only WC observation ends with three `DELIVERED` rows. No manual event
  delivery, financial envelope fabrication or authority SQL injection is used.
- After source retirement, new calculation is correctly denied while the
  stored CLOSED history remains readable with unchanged projection/snapshot.
  Native append-only history also remains unchanged. Present custodian session
  revocation and cross-Tenant denial pass. Current audit-action revocation and
  cross-company refusal additionally retain their real OA/EOS component tests;
  those are not relabeled as extra installed HR-user suspension journeys.
- EOS diagnostic snapshot initialization errors and 500 responses are both
  zero, versus the preserved R11 errors. All nine generated schemas and Docker
  containers/networks/volumes are removed; public snapshots are unchanged.
- Fifteen `001_`-`015_` installed screenshots are retained in
  `reports/mybee/w80-ca00za9h4-nex-hr-history-60f72e0cf96d/`. Screenshot `014_`
  was visually inspected: stored history is visible; the existing generic
  warning for unavailable new roster/review data remains. Refining that warning
  is not part of this backend correction. The separate Full Web UI suite has
  sixteen screenshots; it is not substituted for these installed images.
- Fresh two-worker `ca00i7` Full Gate R5, with admitted 300-second warm-up,
  PASSes through final shell exit **0**. It executes 2,131 files exactly once:
  **28,211 passed, 288 explicit opt-in skips, zero failures/errors**. Python
  test-phase closure is 3,492.258 seconds, not a claim about total shell time.
  No prior partial/supplemental coverage is merged into this execution.
- React 274/274, production cutover, Full Web (six journeys, 73 checks,
  sixteen screenshots), contract/dependency audits and all later smoke/closure
  commands PASS. Existing deprecation/bundle warnings are not new blockers.

| Fresh Full Scope | Statement | Branch | Unchanged Floor |
|---|---:|---:|---|
| Aggregate | 96.03% | 94.23% | 96% / 94% |
| HR | 99.65% | 98.57% | 98% / 96% |
| EOS | 96.96% | 94.15% | 95% / 94% |
| Shared runtime | 98.45% | 97.53% | 95% / 94% |

The standalone runtime Slice's FAIL receipt is preserved. Its required fallback
is now resolved by this fresh complete Full Gate plus explicit shared-package
scope checks, not by lowered/excluded coverage or relabeling the failed Slice.
Likewise R11 and earlier installed failures, R4's Web timeout and its separate
replay remain historical failures; R12/R5 are distinct successful executions.

Evidence: `reports/quality/w80-ca00za9h4e-closure.json`,
`reports/deployment/mybee-w80-ca00za9h4-installed-history-r12.json`,
`reports/quality/w80-ca00za9h4d-wc-ack-r12.json`,
`reports/quality/w80-ca00za9h4c-full-r5-receipt.json`, and
`reports/coverage/w80-ca00za9h4c-b7ff5c45-full-r5-20261228/`.

H.4E and H.4's historical authority installed boundary are CLOSED. G re-entry is
`GRANTED_FOR_SEPARATE_RECONCILIATION`; parent A.9 remains `NOT_GRANTED`, Stage B
`BLOCK`. Reconcile remaining actual HR document/effect, manager review/reopen,
ACK-loss and installed backup/restore acceptance before a separate parent
decision; component implementations are not reported missing. No DGX call or
push was performed. Subsequent closing documentation does not change the
validated executable/test source.
