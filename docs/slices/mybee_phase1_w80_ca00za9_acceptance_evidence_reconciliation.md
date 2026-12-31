# W80-CA00Z-A.9 Acceptance Evidence Reconciliation

- Date: `2026-12-31`.
- Status: `EVIDENCE_RECONCILED_PARENT_ACCEPTANCE_OPEN`.
- Parent installed acceptance: `NOT_GRANTED`; Stage-B entry: `BLOCK`.
- Original reconciliation executable baseline: `b7ff5c450a206d5edbcf075035b786c893a84be6`.
- Original reconciliation base: `618f584b89aa42f388746f6c12fb0d4573fd7a0b`.
- Scope: reuse existing evidence, supplement test variants and reconcile only
  missing acceptance. No product handler, migration, queue, worker, lock,
  permission grant, deployment configuration or runtime threshold is changed.

## Evidence Rules

The canonical requirements remain [Stage A Section 18 and A.9](../transition/MyBee_Phase1/NeX_MyBee_W80_CA00Z_A_Work_Schedule_Access_Event_Leave_Exception_and_Attendance_Period_Close_Foundation_v1.0.md).
No requirement is waived by this record. `REUSED` means the named source-bound
proof remains usable, not that every parent requirement is installed PASS.

- `UNIT`: deterministic/SQLite/transport-isolated branch verification.
- `PG_COMPONENT`: actual owner databases with explicitly component setup,
  in-process forwarding and test tokens. Not Compose/TLS installed acceptance.
- `INSTALLED`: actual signed Compose/public AE/Web and existing owner processes.
- `FULL`: repository regression/coverage/shell/Web quality, not business authority.

Fixture data may supply test inputs. It cannot inject positive authority into
installed acceptance. The existing root/invitation credential bootstrap remains
separate from public creation of Tenant, employees, organization and review.
SQL business mutation and history rewriting remain prohibited in installed
acceptance. Component setup is never silently relabelled as public provisioning.

## Reusable Receipts

| Key | Source and receipt | Actual scope |
|---|---|---|
| I12 | `b7ff5c45`; `reports/deployment/mybee-w80-ca00za9h4-installed-history-r12.json` | Public setup/catalog, governed historical source, 21 day revisions with replay, month close, actual owner/worker restart, source rejection/correction/retirement, current revocation, zero residue |
| ACK12 | Same source; `reports/quality/w80-ca00za9h4d-wc-ack-r12.json` | Three history-review events persisted as `DELIVERED`; not HR-effect ACK loss |
| OCI12 | Same source; `reports/deployment/mybee-w80-ca00za9h4-r12-oci-image-build.json` and `mybee-w80-ca00za9h4-r12-ae-runtime-image.json` | Ten images and packaged runtime, not new parent business proofs |
| F5 | Same source; `reports/quality/w80-ca00za9h4c-full-r5-receipt.json`, corresponding `full-test-phase.json`, JUnit, coverage and final shell log | Final exit 0; 28,211 passed, 288 explicit opt-in skips, 2,131 files exactly once; aggregate 96.028759%/94.227489%, HR 99.650594%/98.574822% |
| H4E | `reports/quality/w80-ca00za9h4e-closure.json` | Derived index; original receipts remain authoritative |
| E-Web | `reports/mybee/w80-ca00za9e-attendance-review/receipt.json` | Seven real-browser component images; ASGI forwarding/test JWTs, not installed TLS |
| I6-r5 | `6f3dd32b`; `reports/deployment/mybee-w80-ca00za9i6-installed-cancellation-r5.json`, corresponding `.db.json` and screen-integrity receipt | Five-class original approval-to-effect, governed cancellation, partial/full/multi-date, rejection, real HR outage/BLOCKED, restart/redrive, original immutability, replay and zero residue; 55 numbered screens |
| I6-F1 | Same source; `reports/quality/w80-ca00za9i6-full-r1-receipt.json` | FAIL: 13 stale I.4 current-deployment expectations; post-owner/aggregate closure not run. I.6C retains this failure and replays the complete Gate |
| I6-F5 | `dd364a9e`; `reports/quality/w80-ca00za9i6-full-r5-receipt.json` and `w80-ca00za9i6-final-closure.json` | Complete Full Gate and HR/EOS/shared scope PASS; 28,821 passed/333 opt-in skips/zero failures; 2,160 exactly-once files; aggregate 96.01323753663574%/94.15760079120368%; React/Web PASS |
| J-r3 | Product images `6f3dd32b`; working-tree harness based on `1f45ce9c` with exact file hashes; `reports/deployment/mybee-w80-ca00za9j-installed-exceptions-r3.json` and `reports/quality/w80-ca00za9j-closure-r3.json` | Seven exception kinds through public draft/independent approval/signed EOS outbox/HR materialization; separate rejection, restart/replay, 49 numbered screens and nine-DB/Docker zero residue; not a new Full Gate |
| K-r4 | Product images `6f3dd32b`; working-tree harness based on `71a3b119` with exact file hashes; `reports/deployment/mybee-w80-ca00za9k-installed-entitlements-r4.json` and `reports/quality/w80-ca00za9k-closure-r4.json` | Public five-class ISSUE and ten ADJUSTs, bounded concurrent replay, immutable opening/receipt/ledger, self balances, restart, suspension/reactivation without credential bypass, 31 numbered screens and nine-DB/Docker zero residue; fresh HR Gate 901 PASS at 99.48437973915681%/98.39034205231388%; not a new Full Gate |
| L-r3 | Product images `6f3dd32b`; working-tree harness based on `496a9289` with exact four-file hashes; `reports/deployment/mybee-w80-ca00za9l-installed-period-reopen-r3.json` and `reports/quality/w80-ca00za9l-closure-r3.json` | Real reason/acknowledgement/cancel dialogs, CLOSED/REOPENED/CLOSED chain, immutable original and conserved two capacity snapshots, current-authority/stale/changed denials, restart/replay, 25 numbered screens and nine-DB/Docker zero residue; fresh HR Gate 901 PASS at 99.48437973915681%/98.39034205231388%; not a new Full Gate |
| M-r1 BLOCKED | Product images `6f3dd32b`; working-tree harness based on `63e3a762`, nine exact harness hashes; `reports/deployment/mybee-w80-ca00za9m-installed-employee-self-r1.json` and `reports/quality/w80-ca00za9m-blocker-r1.json` | Public ordinary-user provisioning, no implicit HR scopes; shared initial DRAFT creation returns 200/200/200/409 for identical concurrent inputs. Four provisioning/failure screens and nine-DB/Docker zero residue; no self grant/read/restart proof or parent row closure. HR source/tests reuse L Gate, not a new M Gate |
| M-A source/DB | Working tree based on `63e3a762`, exact critical-source hashes in `reports/quality/w80-ca00za9ma-closure-r1.json`; installed image `6f3dd32b` remains unchanged | Generic EOS identity transaction lock; actual four-copy concurrency, replay/reconnect/separate-process restart, conflict/rollback/timeout/tenant isolation; eleven-case actual-DB compatibility PASS and nine-DB zero residue. Fresh EOS Gate 4,064 PASS at 96.7829607854013%/94.15774099318404%; fresh HR Gate 901 PASS at 99.48437973915681%/98.39034205231388%. Component/source closure only, no installed SELF or parent row closure |
| M-r2/r3/r4 BLOCKED | Clean `51fc6462` canonical release/packaged AE reports `mybee-w80-ca00za9m-r2-*`; `reports/quality/w80-ca00za9m-image-promotion-r2.json`; separate r2/r3/r4 installed and `.db.json` receipts preserve harness byte hashes | EOS image contains the actual generic lock; four-copy creation and independent history approval pass. r2/r3 expose two strict harness expectation mismatches; r4 reaches own-data/mobile/restart/revocation then exposes missing SELF menu/route admission. All nine-DB/Docker cleanup PASS; 19 r4 screens are partial, not installed closure. M-B source verification passes; new image/replay pending |
| M-r5 / M-B PASS | Clean product/harness `e44f31ca`; new canonical/packaged AE r5 images and actual running Web/EOS identity checks; `reports/quality/w80-ca00za9m-closure-r5.json` and `w80-ca00za9mb-closure-r5.json` | Four-copy replay, independent source approval, SELF-only grant, 60 days for two employees, separate balances, query/field/privacy denials, desktop/mobile pagination, actual owner/worker restart, exact replay, revocation/active-user login without SELF/explicit regrant, immutable native/closed history; 27 numbered screens and nine-DB/Docker zero residue. Rows 13/16 ordinary SELF/admin-isolation subsets CLOSED; broader matrices remain open |
| N-r1-r4 FAIL retained | Separate installed and `.db.json` receipts under `mybee-w80-ca00za9n-*`; clean image baselines `8da8dd03`, `30cc2660`, `8d2702a2`, then external hash-bound harness corrections | Source re-registration, public-command field, review-period whitelist and outside-employee 404 expectation mismatches remain visible; no parent closure from partial screens; each attempt has unchanged nine-DB/runtime cleanup |
| N-r5 PASS | Clean r3 images `8d2702a2` plus exactly two hash-bound external harness/test differences, no image-context drift; `reports/quality/w80-ca00za9n-closure-r5.json` and actual running Web/EOS identity receipt | Public manager hierarchy and independent historical-source approval; non-empty team/peer/group review (2/1/3), company and foreign-selector refusal, actual restart, current leadership termination with ACTIVE OA scopes, old cached staff withdrawn, replacement view exact and former-manager SELF retained; 120 immutable original days plus four new revisions, three leadership-history appends, 24 numbered screens and nine-DB/Docker zero residue. Rows 8/13/16 named manager subsets CLOSED, not payroll/Platform/ACK-loss/DR/AG or parent A.9 |
| O-r1 FAIL retained | `reports/deployment/mybee-w80-ca00za9o-installed-platform-hr-isolation-r1.json` and matching nine-DB receipt; image baseline remains N-r3 | Tenant administrative isolation passes; the shared UI login helper ignores a Tenant argument after the Web default switches to the business Tenant, so Platform re-login fails. Eleven partial screens and unchanged cleanup retained; no scope/profile expansion |
| O-r2 PASS | Reused N-r3 clean images `8d2702a2`, complete OCI-context/builder equivalence and exact O harness hashes based on `53fa7142`; `reports/quality/w80-ca00za9o-closure-r2.json` | Existing public Platform bootstrap creates the Tenant; explicit-Tenant public credential login requests no roles/scopes, real Platform/Tenant capabilities/UI and no implicit HR. Both roles' twelve valid HR probes plus forged header repeat after actual restart: 52 typed 403s, HR positive data unchanged (30 days/one close/one capacity), 23 numbered screens and nine-DB/Docker zero residue. Row 13 administrative HR-isolation subset CLOSED; payroll contract/ACK-loss/DR/AG/parent remain OPEN |
| P.3-r3 PASS | Clean product images `0415ed46`, external harness `9f031103`, full OCI-input equivalence; `reports/quality/w80-ca00za9p3-closure-r1.json` | Real dedicated OpenBao key custody/rotation/outage recovery, signed minimal payroll reads, public reopen/reclose, owner/worker restart, current scope revoke/regrant and suspension with no credential-recovery bypass; 47 numbered screens and nine-DB/Docker zero residue. Row 13 installed payroll subset CLOSED; post-HR-commit ACK loss, consistent installed DR/AG and parent A.9 remain OPEN. Failed R1/R2 receipts retained |
| Q-r3 PASS | Same clean product images `0415ed46`, hash-bound uncommitted external harness based on `3f1d1574`, full OCI-input equivalence; `reports/quality/w80-ca00za9q-closure-r1.json` | Public leave/cancellation with independent organization approval and HR consent; actual HR commit before real HTTPS ACK discard, EOS PENDING with retryable error, two real restart-time 502s then same-event PUBLISHED on attempt 4. Identical HR receipt/ledger, one compensation pair, original history/balance conserved; 24 numbered screens, repeated four-worker startup/heartbeat/token proof and nine-DB/Docker zero residue. Named installed post-HR-commit ACK-loss gap CLOSED; DR/AG and parent remain OPEN. R1/R2 FAIL retained |
| R-r4 PASS | Same clean product images `0415ed46`, exact uncommitted external harness based on `e2c9c4fd`, full OCI-input equivalence; `reports/quality/w80-ca00za9r-closure-r2.json` | Consistent quiesced nine-schema logical bundle, fresh original-name namespaces after quarantine, 327 tables/4,879 rows and canonical metadata conserved, 36 actual restore probes; pending public cancellation delivered, public exact/changed replay, two restarts/four current worker heartbeats, immutable original/close, current revocation and 1,440-minute balance. Twenty-four numbered screens, nine-DB/Docker zero new residue. Row 17 logical DR subset CLOSED; retained custody/storage, not cluster/PITR/HA/production RPO/RTO. AG and parent remain OPEN; R1/R2/R3 FAIL retained |

I.6 r5 reuse is bounded by
`reports/quality/w80-ca00za9i6c-installed-r5-source-equivalence-r2.json`: no product,
Web, contract, deployment, build-runner or wheel input change through I.6E. Keep its
original image/source IDs. Its requester/organizational/HR-consent/recovery
proofs do not cover the entire self/manager/group/payroll/admin role matrix.
K-r4 separately closes the installed manual ADJUST gap; its original component
proofs remain component. L-r3 closes row 11's explicit installed reopen/reclose
and confirmation-screen gap, while preserving both original and post-reclose
history guards. A real HR outage is not an ACK-loss fault. Rows 8, 13, 16 and 17
retain their named installed supplements. Final read-only checks match all nine public-row
digests/schema namespaces with original installed cleanup; this is not a new
schema/index admission or restore proof. I6-F5 is actual fresh repository
acceptance, not reused/merged focused coverage. The final docs-only commit does
not relabel its executed `dd364a9e` source. Parent A.9 stays NOT_GRANTED/B BLOCK.

I12 preserves fifteen consecutive `001_` through `015_` screenshots under
`reports/mybee/w80-ca00za9h4-nex-hr-history-60f72e0cf96d/`. Their bytes, sequence
and recorded hashes must match before reuse. The separate Full Web suite's
six journeys/sixteen images are not these fifteen installed HR images.

F5 is reused as the executable-baseline Full Gate, not relabelled as a new
exact-head Full Gate after test-only supplements. Its 288 skips do not prove
any opted-in PostgreSQL or installed case. No coverage is merged from these
supplements into F5. The standalone shared-runtime Slice coverage FAIL and its
approved fresh Full Gate fallback remain separately visible in H4E.

## Parent Acceptance Matrix

Numbers match the original eighteen requirements. The table distinguishes
algorithm/authority coverage from the still-required installed boundaries.

| # | Requirement | Existing or supplemented evidence | Remaining boundary |
|---|---|---|---|
| 1 | Calendar/schedule release, replay, conflict | I12 public release/replay; A.3 unit conflict cases in F5 | Reuse; do not repeat full provisioning solely for this row |
| 2 | Standard/flexible/overnight resolution | D.2/D.3 schedule-window/math tests in F5; I12 standard profile | Reuse component algorithm proofs; no all-profile installed claim |
| 3 | Duplicate/changed/late/out-of-order access | A.4 unit branches in F5; I12 actual access admission | Reuse; installed normal ingestion is not changed-duplicate proof |
| 4 | Annual/half-day/hourly/summer/unpaid leave | Component variants plus I.6 r5 signed/public five-class original approval-to-HR effect | Installed positive path PASS; insufficient/conservation negatives reused from protected components |
| 5 | Direct/trip/remote/missing-punch/device failure | Existing v2 component variants/D.7 correction plus J-r3 actual public draft, independent approval, seven signed owner effects, rejection and restart/replay | Installed exception path CLOSED; no new product handler or daily reducer; successful submit replay/installed ACK loss not claimed |
| 6 | No-event candidate before confirmed absence | D.3/A.6 unit branches in F5; D.7 unresolved missing punch | Reuse; raw absence is not an approved disciplinary/payroll fact |
| 7 | Transfer/manager replacement/effective organization | B/D.5 temporal cases, E owner/team SQL; I12 independently reviewed historical source; N-r5 public current leader termination/replacement with immutable history | Current leader replacement proved; full employee transfer/reorganization is not inferred from it |
| 8 | Current manager and former-manager denial | B/E component evidence plus N-r5 non-empty team/group views, current leadership termination despite ACTIVE OA scopes, former-leader 403, replacement exact view and cached-staff withdrawal | Named current/former-manager subset CLOSED; unrelated transfer/payroll/Platform matrices retain their own boundaries |
| 9 | Opening/reservation/usage/cancellation/adjustment conservation | C-B actual ISSUE/consume/ADJUST/concurrency; I.5 concurrent matrix 41 PASS; I.6 r5 five-class cancellation/recovery; K-r4 public five-class ISSUE/ADJUST, concurrent/restart replay, immutable source and conserved public balances | Installed manual ADJUST gap CLOSED; reuse I.6 cancellation and protected negative/conservation proofs at their own scopes; granular delegation and credential recovery are not claimed |
| 10 | Deterministic day/evidence replay | I12 21 day revisions/exact replay, native history hash checks; D.7 correction/replay | Reuse; new effect variants must use the same existing engine |
| 11 | Preview/unresolved/close/concurrent/reopen/correction | D.7/E actual PostgreSQL/public-AE component cases; I12 installed close/restart; L-r3 actual reason/acknowledgement/cancel UI, immutable three-revision reopen/reclose, restart/replay and negative controls | Installed explicit reopen/reclose boundary CLOSED; unresolved/concurrent/correction component proofs retain their own scopes |
| 12 | Capacity totals and private Stage-B projection | D.5/D.7 conservation and partial-window refusal; I12 frozen capacity snapshots | Reuse; Stage-B implementation/entry is not authorized by a component PASS |
| 13 | Self/manager/group/HR/payroll/Tenant/Platform projections | A.8/E privacy/OA unit cases; E team SQL; I.6 requester/organizational/HR-consent/recovery; M-r5 SELF/admin isolation; N-r5 team/group; O-r2 ACTIVE Platform/Tenant capability and HR API/menu/direct-URL isolation, 52 typed refusals and preserved positive HR data after restart; P.1 typed/current authority, P.2 signed owner/AE PostgreSQL component and P.3-r3 real custody/minimal payroll UI/restart | SELF, team/group, administrative HR-isolation and installed payroll subsets CLOSED at their named sources. Payroll result is finalized minutes only, not salary calculation; capacity is not payroll and admin titles never grant employee content |
| 14 | Tenant/suspension/revocation/stale/malformed/ambiguous denial | F5/C-B/D.7/E negatives; I12 custodian/source retirement; N-r5 current leadership, outside-employee/stale/cross-company denials; O-r2 administrative HR refusals including forged Tenant/subject queries/headers; P.3-r3 current payroll scope/user revocation, company/selector/header denials, key revocation and custody outage | Reuse each named scope; no credential-recovery, second populated business Tenant or unrelated fault acceptance inferred |
| 15 | Actual owner PostgreSQL restart/replay | I12 actual OA/AE/WC/EOS/HR/process restart; D.7 reconnect; I.5 actual PostgreSQL ACK-loss matrix; I.6 r5 actual outage/BLOCKED/restart/redrive without duplicate compensation; Q-r3 actual committed cancellation ACK loss and same-event publisher retry after owner/worker restart | Named installed post-HR-commit ACK-loss gap CLOSED at Q-r3; stable receipt/ledger and one compensation pair, no manual redrive. Reuse other variants at their original scopes; ACK12 alone remains history-event ACK only and no DR acceptance is inferred |
| 16 | Authenticated self-service and HR Web | I12 operator/close/restart; E-Web component self/mobile/reopen; L-r3 reopen/reclose; M-r5 desktop/mobile SELF scope/pagination/regrant; N-r5 manager/group/replacement and stale-roster withdrawal, 24 screens | Installed ordinary SELF and manager-review subsets CLOSED; L-r3 retains its separate reopen-screen proof; no broader role/privacy/AG UI acceptance inferred |
| 17 | Compose/OCI/readiness/DR/AG/zero residue | OCI12/I12 readiness/DEBUG logs/cleanup; original HR schema pg_dump/restore component; R-r4 consistent nine-schema installed logical backup/restore, 36 probes, public replay/pending delivery/repeated restart and zero new residue | Named installed logical DR subset CLOSED; explicit AG HR logs/metrics observation remains OPEN. Retained OpenBao/object store and same test databases are not cluster/custody/PITR/HA/production DR admission; raw Docker logs are not AG proof |
| 18 | Full Gate, no authority fixture/DB mutation | I6-F5 Full/scopes PASS at `dd364a9e`; M-A fresh EOS/HR Gates; M-B/N Web/Node/React/Python QA; N/O installed image/hash reconciliation, nine-DB cleanup and identical-byte HR Gate reuse | Full Gate CLOSED only at its original source; O's focused 24/regression 256, 2,168-file inventory and reused immutable images are not a new Repository Full Gate. Opt-in skips do not waive remaining DB/provider/parent requirements |

Underlying source/protected records: [D.1-D.7](mybee_phase1_w80_ca00za9d_attendance_capacity_execution.md),
[E review](mybee_phase1_w80_ca00za9e_ae_web_month_close.md),
[C-B entitlement](mybee_phase1_w80_ca00za9c_b_entitlement_api.md),
[H.4 final evidence](mybee_phase1_w80_ca00za9h4e_closed_audit_snapshot.md).

[M employee-self supplement](mybee_phase1_w80_ca00za9m_installed_employee_self.md)
now closes its ordinary SELF/Tenant Admin isolation subset through M-r5.
Its 113 focused/139 entry regressions and input-only harness extensions are not
installed SELF acceptance. The subsequent
[M-A owner-transaction corrective](mybee_phase1_w80_ca00za9ma_electronic_draft_concurrency.md)
closes the initial-create source/actual-PostgreSQL boundary with fresh EOS/HR
Gates, preserving the original M-r1 FAIL. The subsequent clean `51fc6462` release
and actual installed four-copy replay prove the EOS fix is deployed. r4 exposes
the separate [M-B SELF navigation authority](mybee_phase1_w80_ca00za9mb_self_navigation_authority.md)
gap after correct OA revocation/re-login. The approved local M-B commit and new
`e44f31ca` images complete the same public M journey as r5, with explicit SELF
menu/direct-URL admission and unchanged backend authority. No broader row is
waived, no partial FAIL is accepted and no later source is relabelled as the old
Full Gate. Parent A.9 remains NOT_GRANTED and Stage B remains BLOCK.

## Narrow Supplements

1. Reuse the existing C-B approved-leave test with five explicit leave classes,
   positive and insufficient proven balances, exact replay, protected projection
   and negative adjustment. Legacy component credits still cannot fund usage.
2. Reuse the existing v2 exception transport test with direct-to-site, business
   trip, remote work, missing IN, missing OUT, device failure and correction.
   Verify the owner-derived source, immutable receipt and stored typed exception.
3. Re-execute existing actual PostgreSQL C/C-B/D.7/E and schema-restore cases,
   without pretending their component transport is signed installed traffic.
4. Reconcile D/E component organization input with the monthly adjacent-shift
   observation window. A November-1 foundation cannot prove October-31 coverage.
   Supply an earlier native organization input at creation, not a history update
   or fabricated receipt. Add a pre-foundation negative control with aligned
   component observation clocks; current owner authority must still reject it.
5. Revalidate HR at unchanged `98%/96%`, test ownership exact-once and original
   receipt/screenshot integrity. Do not rebuild unchanged product images or
   rerun one hour of Full Gate solely to change evidence labels.

### Verified Results

| Check | Result and receipt |
|---|---|
| Leave/exception component variants | 74 passed; `reports/quality/w80-ca00za9-acceptance-variants-r1.xml`; fourteen additional parametrized cases, not seventy-four new cases |
| EOS/native-history/OA/parent-admission/orchestration regression | 79 passed; `reports/quality/w80-ca00za9-acceptance-authority-regression-r1.xml` |
| Actual OA/WC/EOS/HR PostgreSQL component replay | 11 passed, no skips; `reports/quality/w80-ca00za9-acceptance-reconciliation-postgres-r4.xml` |
| Public database snapshots | All nine owner snapshots unchanged; `reports/quality/w80-ca00za9-acceptance-reconciliation-db-r4.json` |
| Generated schema cleanup | Forty owner-schema observations are zero; schema-restore test also asserts final teardown |
| Strict HR owner Gate | 738 passed, no skips; 5/5 commands; 131.762 seconds; statement 99.615653%, branch 98.574822%; original 98%/96% floors unchanged |
| HR Gate receipts | `reports/quality/w80-ca00za9-acceptance-hr-receipt.json` and coverage `w80-ca00za9-acceptance-hr-gate.json` |
| Full ownership inventory | 2,131 files exactly once, zero missing/duplicate; `reports/quality/parallel/w80-ca00za9-acceptance-ownership.json`; no class/manifest change |
| Existing release/image/source identity | OCI12 source, release-set digest and packaged AE image match I12; services/apps/contracts/database/deployment/domains/scripts unchanged from `b7ff5c45` |
| Existing screenshot integrity | All fifteen I12 PNG signatures, consecutive sequence and H4E byte hashes match |
| Derived read-only evidence index | `reports/quality/w80-ca00za9-acceptance-reconciliation.json`, status `RECONCILED_PARENT_BLOCKED`; original receipts remain unchanged |
| Ruff and whitespace | Changed tests pass Ruff; `git diff --check` passes |

The original PostgreSQL R1 has five failures from insufficient component
foundation coverage. After input correction, R2/R3 have ten passing cases and
one failure in the newly added negative test's clock/expectation setup. R4 aligns
both observation clocks, observes genuinely incomplete history and asserts
strict `HR_AUTHORITY_INCOMPLETE`/409 refusal; all eleven cases pass. Every failed
receipt remains separate; no expected result, product guard or failed test is
removed to manufacture PASS. Native history is appended only by existing owner
commands, not rewritten. Component JWTs and setup remain explicitly component.

At that original reconciliation checkpoint, no new installed run, screenshot
capture, OCI build or Repository Full Gate was executed. Subsequent I.6 and J-r3
supplements are separately recorded above. I12 and F5 retain their original
source/scope. The fresh HR Gate and supplemental tests do not grant parent A.9
or Stage-B entry.

## Structural Gap: Governed Leave Cancellation

The additive [A.9I cancellation contract](../transition/MyBee_Phase1/NeX_MyBee_W80_CA00Z_A_9I_Governed_Leave_Cancellation_and_Balance_Restoration_Contract_v1.0.md)
now records source-backed policy, compensation, storage and I.1-I.6 sequencing.
The [I.1 foundation](mybee_phase1_w80_ca00za9i1_typed_cancellation_and_storage.md)
implements separate typed contracts, existing immutable EOS catalog policy
storage and additive HR migration 2710, with actual isolated-schema PostgreSQL
proof. I.1 focused and HR/EOS owner Gates pass. No ACTIVE catalog/runtime admission is
granted; EOS approval/source/outbox, HR compensation/net evidence, public entry
and installed proof remain open. SQL USE_REVERSAL admission is not an activated
consumer or a restored employee balance. Existing v2 contracts are unchanged.

[I.2A owner read](mybee_phase1_w80_ca00za9i2a_hr_basis_read_and_eos_dependency.md)
is subsequently CLOSED: actual four-owner PostgreSQL/loopback TLS, HR 799 and
EOS 3,855 owner regressions pass with unchanged public snapshots. It supplies
typed original receipt/entitlement/ledger/month facts, not a cancellation grant.
I.2 subsequently implements approval/source/outbox and the signed owner source
GET; its [fresh record](mybee_phase1_w80_ca00za9i2_eos_cancellation_workflow.md)
preserves scope, actual PostgreSQL and final Gate results. The subsequent
[I.3 owner record](mybee_phase1_w80_ca00za9i3_hr_compensation_and_net_attendance.md)
closes atomic HR compensation/net day evidence with actual PostgreSQL and a
strict 841-pass HR Gate at 99.500936%/98.353909%. Migration 2711 extends only
the existing immutable day table/indexes to prevent stale cancellation evidence
entering a new close. Public cancellation, installed row-9 closure and the other
parent requirements remain open; component proofs do not grant A.9/Stage B.

Original requirement 9 includes cancellation. Current
`nex_runtime.hr_effect_contracts.HR_EFFECT_OPERATIONS` admits request, adjustment,
direct-attendance and flexible-schedule operations, but no leave cancellation.
`VerifiedHrApprovalEffectService` materializes approved leave as `RESERVE` and
`USE`; `HrEntitlementCommand` ISSUE/ADJUST is an entitlement decision, not an
approved leave-document cancellation. A legacy `RELEASE` event and its arithmetic
test do not supply the missing current OA/WC/EOS authority contract.

Do not add a positive authority fixture, call legacy component APIs, issue an
arbitrary compensating entitlement, or mark the requirement deferred without an
approved amendment. The separate product contract fixes the following boundaries;
I.1 closes only their typed/storage foundation:

- original approved document/revision/effect and immutable cancellation lineage;
- current requester/HR rights, independent approval and SoD;
- whether cancellation is allowed before the date, after partial use, or after
  month close, and which periods require explicit reopen/correction;
- separate reserved RELEASE versus already-used compensation, with conservation;
- deterministic child effect, existing EOS outbox/HR receipt/ledger replay and
  restart/ACK-loss handling, retaining historical effects;
- public AE/UI entry and owner-derived authority, no new queue/process by default.

This reconciliation neither invents that policy nor weakens the existing typed
effect contract. A.9 cannot close on the strength of raw ledger support alone.

## Remaining Installed Work, In Reuse Order

[A.9N manager/group review](mybee_phase1_w80_ca00za9n_installed_manager_review.md)
is now CLOSED at installed r5 for its named rows 8/13/16 subsets. Existing manager
profiles, H.4/G/L/M hooks and public owner APIs suffice. Its only product change
is the generic cached employee-selector denial guard; no OA/backend/schema/queue
changes. Keep the four earlier FAIL receipts, clean image `8d2702a2` and external
runtime harness hashes distinct. HR 99.48%/98.39% is reused only at identical
HR/shared/selected-test/quality bytes, not merged or a fresh Full Gate.
The subsequent
[A.9O administrative HR isolation](mybee_phase1_w80_ca00za9o_installed_platform_hr_isolation.md)
is now CLOSED at installed r2 for its row-13 subset: current Platform/Tenant
administrative capabilities are positive, but no employee HR content or command
authority follows from them. It reuses unchanged product images and public
credential login with an explicit Tenant, not browser-requested admin scopes.
At O's source boundary, payroll-specific human/service identity, signed summary
and authorized owner/public consumption were absent. The subsequent
[A.9P payroll contract reconciliation](mybee_phase1_w80_ca00za9p_payroll_attendance_contract.md)
now freezes the source-backed design only: dedicated current OA/company scope,
minimal finalized minute facts, immutable source references, HR-purpose signed
delivery and reopen/currentness rules. A.9P.1-P.3 must implement and prove those
boundaries; no runtime profile/response or positive payroll proof is fabricated
by the design. Installed
post-HR-commit ACK loss and consistent DR/AG observation also remain.
The first implementation,
[A.9P.1 typed payroll authority foundation](mybee_phase1_w80_ca00za9p1_payroll_attendance_foundation.md),
adds the explicit OA profile, context-only action and unsigned HR preparation
over existing immutable storage. At that P.1 boundary no payroll HTTP success or
signed response was activated; P.2/P.3 retain their separate scopes below.
P.1's fresh HR Gate (982 PASS /1 explicit legacy opt-in skip; 99.56% statement
/98.63% branch at unchanged 98%/96% floors), actual four-owner PostgreSQL
component and nine-DB cleanup are indexed by
`reports/quality/w80-ca00za9p1-closure-r1.json`. They do not substitute for the
P.2 payload-signature boundary or installed payroll acceptance.
The subsequent [A.9P.2 signed payroll read](mybee_phase1_w80_ca00za9p2_signed_payroll_read.md)
implements purpose-separated key admission, signed HR owner response, strict AE
consumer and post-signing fresh-authority/latest-source checks. Actual four-owner
PostgreSQL component signatures are verified; external installed custody, role
projection and restart/browser proof still belong to A.9P.3. No new queue/table.
P.2's HR Gate is 5/5 PASS, 1,049 PASS /1 separate legacy opt-in skip,
99.57% statement /98.65% branch at unchanged 98%/96% floors. The four-owner
PostgreSQL component and unchanged nine-DB public/schema inventories are indexed
by `reports/quality/w80-ca00za9p2-closure-r1.json`; no installed custody or new
Full Gate is inferred from that index.
The separate [A.9P.3 installed payroll acceptance](mybee_phase1_w80_ca00za9p3_installed_payroll_acceptance.md)
is now CLOSED at R3: actual OpenBao/Compose/PostgreSQL, public independent source
approval, nonempty payroll minutes, purpose-key rotation/outage recovery,
reopen/reclose, actual owner/worker restart and current OA revocation/regrant.
It preserves 30 daily rows/three close revisions/two snapshots, 47 numbered
screens and zero new nine-DB/runtime residue. Product images remain `0415ed46`;
external harness `9f031103` has complete OCI-input equivalence. Metadata-only
payroll logging is verified (AE 65 /HR 38 exchanges), not AG aggregation.
Its fresh HR Gate is 1,050 PASS /1 separate legacy opt-in skip at
99.57% statement /98.65% branch, unchanged 98%/96% floors. Derived index:
`reports/quality/w80-ca00za9p3-closure-r1.json`. No new Full Gate is claimed;
parent A.9/Stage B remain NOT_GRANTED/BLOCK.
The separate [A.9Q installed post-HR-commit ACK loss](mybee_phase1_w80_ca00za9q_installed_ack_loss.md)
is CLOSED at R3. The genuine HR commit precedes discarded real ACK; current
public inspection is APPLIED while EOS is PENDING. Actual owner/worker restart
and two real 502s converge under the unchanged retry policy to the same event
PUBLISHED on attempt 4. HR receipt/ledger hashes and original history remain
unchanged, with one compensation pair, exact restored balance, 24 numbered
screens and nine-DB/Docker zero new residue. Fresh HR Gate: 5/5 PASS,
1,050 PASS /1 existing I.6B opt-in skip, 99.57%/98.65% at unchanged 98%/96%
floors. Index: `reports/quality/w80-ca00za9q-closure-r1.json`. No product/lock/DB
change, new image build, Repository Full Gate, commit or push. R1/R2 failed
attempts remain visible. Parent A.9/Stage B are still NOT_GRANTED/BLOCK.
The HR-limited N topology also observes Tenant
observability 502 (`ae.administration_response_invalid`), separately retained,
not diagnosed or silently accepted as parent AG proof.

The subsequent [A.9R installed logical recovery](mybee_phase1_w80_ca00za9r_installed_logical_dr.md)
is CLOSED at R4. Existing backup/manifest/restore executors recover the latest
quiesced cohort in nine fresh owned namespaces, with identical 327-table/4,879-row
and canonical metadata fingerprints. Pending public approval delivery converges
once; public exact/changed replay and a second actual restart retain identical
HR receipt/ledger/close. All four current worker heartbeats renew. Twenty-four
numbered screens and unchanged nine-DB/runtime inventories PASS. Product images
remain `0415ed46`; external harness base `e2c9c4fd` is bound by exact byte hashes.
HR Gate is reused, not rerun, after verifying 4,673 owner/dependency files and
original report hashes: 1,050 PASS /1 legacy opt-in skip, 99.57%/98.65%, unchanged
98%/96% floors. Index: `reports/quality/w80-ca00za9r-closure-r2.json`. Preserve
R1/R2/R3 failures. This closes only the same-test-database installed logical DR
subset; retained custody/storage, older-backup revocation, physical cluster and
production backup roles/RPO/RTO are outside that proof. AG observation and final
parent decision remain open; no new Full Gate, provider call, commit or push.

1. Reuse completed I.6/J/K public entitlement, document approval/rejection/effect
   and governed-cancellation proofs at their original source/scope, using H.4/G
   public setup, independent review, signed trust and cleanup. Do not recreate
   those completed paths solely to address the still-missing boundaries below.
2. Reuse M-r5 SELF, N-r5 manager/group/outside/former-leader, O-r2 administrative
   isolation, L-r3 reopen/reclose, P.3-r3 installed payroll and Q-r3 installed
   post-HR-commit ACK loss. The missing fault boundary is now explicitly proved;
   do not repeat completed provisioning merely for evidence volume. Preserve
   original receipt/effect identity and all prior closed revisions. These
   proofs do not themselves substitute for R's separate logical DR or AG
   observation.
3. Reuse completed R-r4 consistent logical recovery at its explicit latest-cohort,
   same-test-database scope; never restore over pre-existing public/test business
   schemas. The remaining installed boundary is HR observation through AG
   logs/metrics, not just Docker DEBUG capture. Do not repeat completed DR solely
   for evidence volume or infer untested cluster/custody/old-snapshot recovery.
4. Reconcile all eighteen rows and current-source/contract equivalence, retain
   numbered authenticated images/private logs and zero residue, and issue an
   explicit parent/Stage-B decision only once every required proof exists.

These are missing proofs or a separately identified contract, not permission
to implement new owner services or recreate completed A.1-H.4 components.
DGX is unnecessary. Test-role SUPERUSER observations remain visible and do not
certify production least privilege. No push is performed.
