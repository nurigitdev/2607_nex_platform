# W80-CA00Z-A.9H.4C Current Setup Authority and Period Completeness

- Status: `CLOSED_WITH_H4_R12_AND_FULL_R5`.
- R7 source: `7f102ea7ac56695fcaacad109d0fa382ceaae1c4`.
- No push. Parent A.9 remains `NOT_GRANTED`; Stage B remains `BLOCK`.

Latest H.4 R12 and complete fresh Full R5 at `b7ff5c45` PASS. Current native
setup authority and truthful completeness flags remain distinct; month close,
restart and retired-source audit now pass through the separately approved H.4E
correction. See [H.4](mybee_phase1_w80_ca00za9h4_installed_reentry.md). Earlier
failed executions below are preserved, not relabeled.

## Decision

Administrative schedule assignment and source-identity mapping require current
employee authority, not proof that the employee existed throughout today's
entire attendance window. A new employee's truthful partial-day receipt must
not prevent configuration. Conversely, approved historical membership must
never become present-day membership or current OA permission.

Reuse the existing context/workforce routes, v1/v2 typed receipts, native EOS
employee/company resolver, immutable history, HR command/replay identity and
existing setup stores. No new schema, migration, queue, process or provider.

1. EOS continues fresh OA actor/action authorization and current actor company
   resolution. For employee-scoped setup actions it additionally requires the
   target's ACTIVE employee profile and current native primary membership in
   the requested company. Include that current target binding in source hash
   provenance; governed historical input cannot substitute for it.
2. HR requires the exact employee and unchanged OA revision, a fresh receipt
   observation equal to its authorization check, today's company-local date,
   and a membership interval reaching that observation. Reject ended, stale,
   future, wrong-day, mismatched or missing point evidence before mutation.
3. Keep `history_complete` and `period_complete` truthful. Partial-day setup
   acceptance never marks either complete. Existing strict day, month-close,
   capacity and historical-period consumers remain unchanged.
4. Revalidate authority on replay. Command hashes and stored authority refs
   remain deterministic; current observations are not command identity.

## Verification Order

1. Focused current-point setup refusal/replay tests and real OA/EOS/HR component
   transport tests. Disposable input fixtures are not installed authority proof.
2. Existing H.1-H.4B, setup, day/month, owner-client and workforce regressions;
   preserve HR statement 98% / branch 96% and existing EOS thresholds.
3. Validated-source commit, clean-source OCI/Compose, actual nine-database H.4
   installed re-entry. Require independent approval and real worker delivery,
   PostgreSQL assertions, numbered screenshots, DEBUG evidence and cleanup.
4. Fresh canonical two-lane `ca00i7` Full Gate with 300-second warm-up and
   unchanged aggregate 96% / 94% floors. The interrupted pre-H.4C Full Gate
   (exit 130) and its partial coverage are not reused or treated as PASS.

Stop and record any new product boundary; never inject authority, manually
deliver approval events or mutate installed business state via SQL.

## Source Evidence

- Current-point setup, real OA/EOS/HR transport, H.3 receipt and historical
  resolver regression: 111 passed; `w80-ca00za9h4c-focused-r3.xml`.
- H.1/H.2/H.4A/H.4B and installed runner compatibility: 124 passed;
  `w80-ca00za9h4c-compatibility-r2.xml`.
- HR Slice Gate: 699 passed, 16 existing PostgreSQL opt-in skips; statement
  99.58%, branch 98.33%. Changed setup module is 100% statement/branch.
  `reports/quality/w80-ca00za9h4c-hr.coverage.json`.
- Partial-day setup/restart/replay succeeds with truthful incomplete flags.
  Strict period-close receipt consumption still rejects the same partial day.
  Ended membership, company transfer, suspended target, current OA revocation,
  other Tenant, stale/future/ended/missing point evidence and midnight drift
  fail closed. Approved historical input does not revive native membership.
- Ownership inventory: 2,127 files; resolved missing/duplicate zero. Existing
  ownership rules, immutable locks, receipt schemas and API contracts unchanged.
- Component clocks and in-memory stores are test inputs only. Installed
  acceptance uses actual clocks, signed services and isolated PostgreSQL.
- EOS Slice Gate: 3,796 passed, 93 existing opt-in skips; statement 96.74%,
  branch 94.06%, unchanged 95%/94% floors.
  `reports/quality/w80-ca00za9h4c-eos.coverage.json`.
- Both Slice Gates pass schema/example/OpenAPI checks and product/fixture
  dependency audits. Ruff and whitespace checks pass.
- Clean-source packaging, installed re-entry and fresh Full Gate remain
  pending; source tests do not grant installed or parent acceptance.

## Installed R8/R9 Boundary

- Validated executable source: `0119d75dc4b90e116284eb8262628f6de1da19ff`.
  Ten-image OCI, twelve background/package checks and composed AE build pass.
- Both actual signed/public runs pass native current employee schedule
  assignment and attendance-source identity mapping with incomplete current-day
  history flags retained. Historical source approval/admission also passes.
  R8 reaches successful AE/EOS/HR day reconciliation (200), but the browser
  loses the response; R9 loses a response at a different later setup command.
- Preserve both installed FAIL receipts, seven numbered screenshots per run,
  private DEBUG evidence and the bounded summary
  `reports/quality/w80-ca00za9h4c-installed-boundary-r8-r9.json`.
- Both cleanups pass: nine isolated schemas and Docker resources zero; public
  row/index/trigger/migration snapshots unchanged. No provider call, manual
  approval delivery or installed business SQL mutation is used.
- A separate WC-to-AE contract gap is confirmed: approved non-financial
  electronic documents have their existing authoritative document receipt,
  not a financial `approved_document_envelope`. AE nevertheless requires that
  envelope and returns 400; the WC worker repeatedly restarts. Do not invent
  financial evidence or simply acknowledge invalid deliveries. H.4D source
  review/minimum correction was separately approved after the frozen Full Gate.
- Browser transport failure's exact cause is not proven by owner 200 logs.
  Do not claim the worker restart caused it without browser-level evidence.
  Day replay, month close/restart and the complete parent journey remain open.

## Full Gate R2 And Test-Only Asset Reconciliation

- Fresh `ca00i7` R2 at `0119d75d` finishes FAIL in 2,442.986 seconds. Every
  non-AE owner lane passes; AE has 7,788 passed/47 opt-in skipped and two stale
  active-asset assertions. Integration/coverage closure is not reached; no
  combined coverage or Full Gate PASS is claimed.
- `test_ae_mybee_w80_ca00v4_read_wave_activation.py` expects active checkpoint
  v13. `test_nex_platform_p8_demo_ae_runtime_image.py` expects active runtime/
  coordinator v14 and allocation v8. H.3 already admitted v15/v16/v10; actual
  clean-source image build passes that current immutable combination.
- Reconcile only those tests: resolve the canonical builder activation,
  verify activation/admission content hashes, require both Compose services to
  use its exact release/admission/registry refs, and bind OCI environment paths
  to Compose and the current registry hashes. Retain original v6 history and
  signature/admission/replay tests. No asset bytes, aliases, product code or
  thresholds change. This is not a blind version-number replacement.
- Focused asset/setup regression: 72 passed, Ruff/whitespace pass;
  `reports/quality/w80-ca00za9h4c-asset-setup-regression-r2.xml`.
- Commit the test-only correction, then run a fresh exact-source Full Gate.
  Never merge R2 partial owner coverage into the new run. Installed R8/R9 stay
  bound to their original executable source, not the later test-only commit.
- Test-only source commit `f43744e1` passes the 72 focused cases. R3 then
  correctly fails fast at inventory admission because the changed image test's
  reviewed ownership digest is stale; no pytest lane or coverage closure runs.
  Review confirms the same AE owner and unchanged process/shared-artifact risk
  signals. Refresh only that entry's source digest using the existing canonical
  observation helper; do not relax ownership or move execution lanes. Preserve
  the R3 failure receipt and re-run with a new run ID after inventory passes.

## Frozen Full Gate R4

- Source `7b6c9eb5e49933c027f48c475a726fd1122dc3b7`; fresh run
  `w80-ca00za9h4c-7b6c9eb5-full-r4-20261228`, no partial coverage reuse.
- All owner/runtime, integration, repository-concurrent and protected pytest
  lanes pass. Test-phase closure takes 3,731.691 seconds; 2,127 files are
  assigned exactly once. Aggregate statement 96.03% / branch 94.22%; HR
  99.65% / 98.57%; EOS 96.96% / 94.15%. All original floors remain enforced.
- Overall shell gate is **FAIL**, not PASS: its later React suite times out in
  one Project draft test at the unchanged 5-second default (272 pass/1 fail).
  A same-source, unchanged-input complete React replay passes all 273 tests.
  Preserve `w80-ca00za9h4c-full-r4.log`, its FAIL receipt and
  `w80-ca00za9h4c-web-replay-r4.log`; the replay does not replace the failure.
- The user approved [H.4D](mybee_phase1_w80_ca00za9h4d_nonfinancial_decision_admission.md)
  after this gate ends. Continue minimum non-financial WC-to-AE contract
  correction and installed re-entry. Current-setup semantics are verified, but
  complete installed/Repository Full Gate and parent acceptance remain open.
