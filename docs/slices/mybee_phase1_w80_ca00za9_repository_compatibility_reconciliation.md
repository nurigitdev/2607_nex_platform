# W80-CA00Z-A.9 Repository Compatibility Reconciliation

- Date: `2026-12-27`.
- Status: `COMPATIBILITY_RECONCILED_FULL_GATE_BLOCKED_COVERAGE`.
- Scope: MyBee consumer compatibility metadata, not HR runtime activation.
- User approved reviewed snapshot reconciliation, verification, commit and a
  fresh Full Gate; no push.

## Finding

The first canonical two-lane Full Gate at `8cbd9f24` ran all ten owner lanes
successfully. Serial integration then failed five compatibility assertions:
the active MyBee `platform.lock.json` still bound pre-E/F OA, AE, EOS and HR
OpenAPI bytes. Repository-concurrent passed. Protected repository tests,
combined coverage and shell closure did not run after this failure. It is not
a Full Gate PASS.

The old non-versioned active snapshot has historically been updated with
reviewed forward contracts. It is not one of the immutable versioned deployment
activation/admission locks. Its previous bytes are now preserved before the
active alias is promoted; no frozen design or deployment lock is rewritten.

## Reviewed Changes

- OA: explicit attendance employee/manager/operator authority-profile options.
- AE: owner-derived context/employee selectors and explicit preview/close/reopen
  commands; SELF scope requirement and roster-bounded TEAM/COMPANY projections.
  The three existing read-route authorization declaration changes are recorded,
  not described as purely additive endpoints or silently ignored.
- EOS: attendance context resolver/schema and minimal employee display-name
  projection. Existing READ admission v3 remains unchanged.
- HR: authenticated actor/company period contracts and context/employee
  projections. No new calendar/source writer grant is activated.
- WC/WA, original master/Frozen authority and NSL 0.2.1 wheel/identity are
  unchanged. No existing path is removed.

## Artifacts And Checks

- Preserved predecessor:
  `domains/mybee/compatibility/history/platform.pre-ca00za9e.v1.lock.json`.
- New immutable snapshot:
  `domains/mybee/compatibility/platform.ca00za9-ef.v1.lock.json`.
- Existing active alias: `domains/mybee/compatibility/platform.lock.json`.
- Reviewed semantic-delta receipt:
  `contracts/admissions/mybee/w80_attendance_platform_compatibility.v1.json`.

The checker implementation is unchanged: exact file paths/hashes, six consumer
owners, master ancestry, Frozen authority digest and exact NSL identity remain
mandatory. Existing missing-path/hash/identity negative tests are retained.
New regression binds the predecessor to its Git bytes, the active alias to the
versioned snapshot, the receipt hash and the exact structured OpenAPI delta.

No API implementation, migration, queue, process, Skill, OA grant or runtime
activation is added by this reconciliation. `installed_acceptance_passed=false`
and `stage_b_entry=BLOCK` remain explicit. Parent A.9's missing public setup,
catalog activation and admitted daily reconciliation producer remain separate.

## Evidence

- Failed full run: `reports/quality/parallel/w80-ca00za9-parent-r1-20261227/full-test-phase.json`.
- Semantic comparison: `reports/mybee/w80-ca00za9-parent-20261227/compatibility-semantic-delta.json`.
- Focused compatibility/architecture/execution regression: `63 passed`;
  `reports/quality/w80-ca00za9-compatibility.xml`. This includes all five
  previously failed assertions and unchanged negative checks.
- Supplemental actual OA/WC/EOS/HR PostgreSQL plus strict HR Gate: `628 passed`,
  no skips, 5/5 commands; statement `99.41%`, branch `98.72%`, with unchanged
  98%/96% floors. `reports/quality/w80-ca00za9-parent-hr-gate.log` and scoped
  `w80-ca00za9-parent-hr.json`/JUnit `w80-ca00za9-parent-hr.xml`.
- Fresh canonical R2 at `7e6b89d5d7def9226dd48bce87b6781ad586e06f` passes all
  ten owner lanes, serial integration, repository-concurrent and
  repository-protected: `27693 passed`, `254` existing opt-in skips, zero
  failures/errors across `2104` test files. The five R1 compatibility failures
  are resolved. R1 evidence is preserved and was not reused for R2.
- R2 still exits `1`: combined statement `95.967410%` is below the unchanged
  `96.00%` floor; branch `94.235913%` exceeds the unchanged `94.00%` floor.
  Python test phase PASS is not Repository Full Gate PASS. Shell closure and
  Full Web Acceptance do not run after the coverage failure.
- Full runner log:
  `reports/quality/w80-ca00za9-parent-full-gate-r2-20261227.log`.
  Test-phase/JUnit/coverage evidence is under
  `reports/quality/parallel/w80-ca00za9-parent-r2-20261227/` and
  `reports/coverage/w80-ca00za9-parent-r2-20261227/`.
- Current-source image build and actual signed Compose restart/recovery also
  pass independently, with zero residue. See the
  [parent execution and resume record](mybee_phase1_w80_ca00za9_parent_installed_entry_and_repository_gate.md).
  No installed business journey, Stage-B entry or Full Gate PASS is granted.
