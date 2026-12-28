# W80-CA00Z-A.9H.4D Non-Financial Decision Admission Closure

- Status: `CLOSED_WITH_H4_R12_AND_FULL_R5`.
- User approved H.4D after the frozen-source Full Gate.
- No new table, queue, process, financial evidence, provider call or push.
- Parent A.9: `NOT_GRANTED`; Stage B: `BLOCK`.

Latest [H.4E](mybee_phase1_w80_ca00za9h4e_closed_audit_snapshot.md) and H.4 R12/
Full R5 at `b7ff5c45` PASS, including all three actual delivery ACKs and the
complete installed historical-authority sequence. Earlier R11's failure remains
preserved. The parent A.9/Stage-B boundary is still not granted.

## Source-Backed Boundary

EOS already returns `electronic_approval_document` in its document-signoff
decision receipt. This is the authoritative immutable non-financial document,
not a financial ApprovedDocument envelope. Installed AE nevertheless requires
`approved_document_envelope` before it checks whether any Product wait exists.
EOS commits its valid decision, AE returns 400 and the existing WC worker
restarts with its outbox delivery still pending.

1. Reuse the existing EOS receipt, WC delivery, scoped case identity and AE
   Product wait lookup. Validate schema, tenant, case, locked revision/content
   hash, state and terminal decision identity/time before acknowledgment.
2. Reject mixed financial/non-financial evidence, malformed receipts and
   tenant/case/revision/state drift. Missing financial envelope remains invalid
   for a financial receipt; never manufacture one for an electronic document.
3. A valid non-financial owner decision with no registered Product wait may be
   acknowledged. EOS already durably owns that decision; no AE RuntimeJob or
   synthetic inbox/event is needed for an unsubscribed manual document.
4. A matching financial Product wait is incompatible with non-financial
   evidence and must fail closed. Do not introduce a new Product authority
   kind/event protocol or implicitly activate non-financial coordinators.
5. Preserve current financial resume, NSL approval and existing WC retry/ACK
   semantics. Invalid deliveries are never silently acknowledged or skipped.
6. Use real OA/WC/EOS/AE components for positive regression; fixtures are input
   only. Verify delivery replay/ACK loss and absence of financial rows/jobs.
7. Record bounded browser request-failure metadata (HR path, method, time and
   network error code only). No headers, credentials, query strings or payloads;
   no automatic retry that hides unknown commit outcomes.
8. EOS confirms exact event replay with `created=false`, returning the current
   document rather than a frozen stage receipt. A delayed earlier-stage replay
   may observe a later approver's APPROVED/REJECTED result. Validate that owner
   confirmation, unchanged case/revision and well-formed terminal proof; do not
   require the current terminal actor to equal an earlier event's actor. New
   decisions still require exact terminal actor/time/decision agreement.

## Verification

Focused financial/NSL/non-financial regression, unchanged AE coverage floors,
clean-source commit and OCI/Compose, then the same installed H.4 journey with
real PostgreSQL, independent review, worker delivery, day/month/restart and
cleanup. Stop on new product gaps. Keep HR 98%/96% and all immutable assets.

The prior frozen Full Gate at `7b6c9eb5` has a PASS pytest/coverage phase but
overall FAIL from one Web test's 5-second timeout. Same-source Web replay passes
all 273 tests without edits. Preserve both receipts; neither implies installed
or parent closure. Subsequent executable changes need their own source gates.

The initial AE Slice run was explicitly interrupted (exit 130) after a real
two-stage component reproduction exposed the delayed first-stage replay case.
Its partial coverage is not reused. Add the positive approval/rejection replay
matrix and malformed replay refusals, then run a fresh Slice Gate.

## Source Verification Results

- Final non-financial approval/rejection, delayed-stage replay and malformed
  receipt matrix: 54 passed; `w80-ca00za9h4d-replay-r3.xml`.
- Existing financial Product resume, NSL ACK-loss, history admission and review
  compatibility: 113 passed; `w80-ca00za9h4d-compatibility-r3.xml`.
- Fresh AE Slice Gate: 8,355 passed, 60 existing opt-in skips; statement
  96.28%, branch 94.05%, unchanged 95%/94% floors. Contract, dependency and
  ownership audits pass; `reports/quality/w80-ca00za9h4d-ae-r2.coverage.json`.
  The changed non-financial paths are covered; the module's remaining misses
  are unchanged financial/NSL/error paths, not a module-wide 100% claim.
- Prior expanded pre-replay runs (148 and 171 cases) are preserved separately,
  not substituted for the final source's 54/113 cases and fresh Slice Gate.
- Ruff, JavaScript syntax and whitespace checks pass. No immutable lock,
  schema/OpenAPI contract, HR product source or migration is changed.
- Next: validated-source commit, clean-source OCI and installed H.4 re-entry.
  Observe WC `DELIVERED` with SELECT-only evidence, separately from EOS terminal
  approval; do not manually deliver/ack an event or mutate installed state.

No installed, fresh Repository Full Gate or parent PASS is claimed yet. No push.

## Installed R10 And Harness Reconciliation

- Clean source `173a04be829833b070ee753142ad9ca59ab9c995`: ten-image OCI,
  twelve background/package checks and composed AE image PASS.
- Actual independent approval and EOS admission pass. SELECT-only WC evidence
  observes its real outbox row `DELIVERED`; no manual event delivery/ACK or
  business SQL mutation. The final three-decision ACK matrix remains ungranted
  because the later reject/correction phases are not reached.
- Public HR setup executes 94 successful commands, including all prior-month
  operator events and daily reconciliation/replay. Browser network failures
  are empty in this run; no network-causality inference is needed.
- Overall installed receipt remains FAIL: the harness's exact `getByLabel`
  selector for required `시작일` includes neither the existing `*` label text
  nor its exact accessible-role contract. The product's DateOnlyInput is
  unchanged. G and H.4 scripts must use the exact textbox accessible name;
  preserve required fields, YYYY/MM/DD, waits and assertions.
- Add a regression against the real AttendancePage/DateOnlyInput component,
  classified as focused UI testing, not installed acceptance. No mocked UI
  result replaces the next signed/public installed attempt.
- Preserve `mybee-w80-ca00za9h4-installed-history-r10.json`,
  `w80-ca00za9h4d-wc-ack-r10.json`, seven numbered screenshots and the bounded
  setup failure receipt. All nine schemas and Docker resources are removed;
  public snapshots are unchanged. Parent A.9 remains NOT_GRANTED.
- The harness-only correction passes all 274 React tests (53 files), including
  the exact required date textbox contract, and 84 G/H.4 orchestration cases
  (`w80-ca00za9h4d-harness-r4.xml`). Both Node syntax and whitespace checks pass.
  Product Python/UI source, the AE Slice-verified module and timeout budgets are
  unchanged. Commit this source and rebuild/re-run as a separate R11 attempt;
  never rewrite R10's failed receipt or single-decision ACK observation.

## Installed R11 And Scope Result

- Clean source `e2f1eebf66088569cd7357f89b2a97e06c663409` passes ten-image OCI,
  twelve background/package checks and composed AE packaging.
- Real signed/public independent approval/admission, operator-event/day replay,
  month close and OA/AE/WC/EOS/HR restart recovery pass. A separate source is
  rejected and a successor correction independently approved.
- SELECT-only WC observation records `DELIVERED: 1`, then `2`, then
  `PENDING: 1 / DELIVERED: 2`, then `DELIVERED: 3`. This proves all three actual
  owner decisions received AE ACK and WC persisted delivery. No manual event
  delivery, synthetic financial envelope, Product wait/job or authority SQL
  mutation was used. The overall observation receipt intentionally remains
  `pass=false` because its enclosing installed journey fails later.
- The journey's final failure occurs **after source definition retirement**,
  not correction approval. Recalculation preview is correctly refused with
  `HR_HISTORY_SOURCE_INACTIVE`; querying the already CLOSED month is also
  refused. `AuthenticatedAttendanceReview.invoke()` resolves live roster for
  `close_history` before reading the immutable stored snapshot. Current audit
  read authority and new historical-source consumption need separate review.
- Private EOS diagnostics also contain twelve PostgreSQL `ProgrammingError`
  occurrences at `resolve_roster()`'s read-only snapshot admission: the DBAPI
  connection is already `INTRANS` when `postgresql_readonly` is applied.
  The shared connect hook executes `set_config(statement_timeout,...)`; its
  connection lifecycle is a source-backed investigation candidate, **not a
  fully proven root cause or permission to disable timeout/read-only/snapshot
  protection**. Do not hide these 500/502 responses with retry or accept them.
- Preserve the R11 FAIL receipt, its three-delivery ACK observations and
  `reports/quality/w80-ca00za9h4d-installed-boundary-r11.json`. Thirteen numbered
  screenshots are under
  `reports/mybee/w80-ca00za9h4-nex-hr-history-5e7de2c3b0ef/`; `009_` month close
  and `013_` independent correction review were visually inspected.
- Nine isolated schemas and all Docker containers/networks/volumes are removed;
  public row/index/trigger/migration snapshots are unchanged. No provider call
  or push is performed.

H.4D's scoped non-financial admission and delivery boundary is verified. H.4,
G and parent A.9 are **not closed**. The two new read boundaries are outside
H.4D; stop product changes and request a separately authorized H.4E corrective
before another installed attempt/final Full Gate. R5 Full Gate has not started;
R4 remains overall FAIL with its separately preserved successful React replay.

Proposed H.4E: `Closed-Period Audit Read Authority and PostgreSQL Snapshot
Admission Hardening`. Reuse fresh OA/current-company authority for stored audit
reads, preserve strict active-source completeness for calculation/close and
preserve denial after present permission revocation. Audit pooled connection
initialization/transaction ownership and prove actual PostgreSQL concurrent
snapshot reads without weakening repeatable-read/read-only/statement-timeout
guards. No new table/queue, authority injection or push; retain HR 98%/96%.
