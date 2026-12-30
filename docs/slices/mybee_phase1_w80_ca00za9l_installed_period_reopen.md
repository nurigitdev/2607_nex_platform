# W80-CA00Z-A.9L Installed Period Reopen and Reclose Acceptance

- Date: `2026-12-30`.
- Status: `CLOSED_INSTALLED_REOPEN_RECLOSE_SUBSET`; parent A.9 `NOT_GRANTED`; Stage B `BLOCK`.
- Scope: parent row 11's explicit installed reopen/reclose and confirmation UI.
- Provider: none. Product code, migrations, grants, queues and workers: unchanged.

## Existing Product Boundary

Reuse AE attendance period preview/close/reopen, signed HR transport, fresh
OA/EOS authority, HR's immutable period/capacity tables, advisory-locked owner
transaction, and the existing Web confirmation dialogs. No new monthly engine,
fixture authority, direct SQL business mutation or implicit administrator right.

Compose the H.4 public provisioning and independently reviewed historical source
with I.6's real browser sessions/private sequential screenshots. An optional
post-initial-close hook runs before H.4 freezes its closed-history baseline;
the supplement independently proves the original rows unchanged before that
freeze. Default H.4 behavior and its final exact snapshot guard remain intact.

## Acceptance

1. Capture the initial CLOSED revision and capacity rows with bounded read-only
   SELECT. Public history must bind tenant/company/period, latest ID and revision.
2. Tenant Admin and an ungranted employee cannot reopen or close. Missing reason,
   missing confirmation hash, foreign company and stale target/hash are refused.
   Repeated close without reopening is refused rather than silently adding rows.
3. Open the real reopen dialog: confirmation disabled without a reason; cancel
   leaves history unchanged. Confirm explicitly against the current close ID.
4. REOPENED adds one linked revision and no capacity snapshot. Exact replay is
   stable; changed reason conflicts. Do not claim a capacity API proof if this
   browser role has no admitted capacity-read operation.
5. Re-preview current owner data; the real reclose confirmation requires explicit
   user acknowledgement. Reclose adds a linked CLOSED revision and new capacity
   rows; unchanged input yields conserved totals, roster/day/policy hashes.
6. Verify three immutable close revisions, two capacity sets, close semantic hashes,
   current actor binding, no duplicate command identity and original rows intact.
7. Restart real owners/workers; replay both commands and reject changed/stale
   requests without new rows. Fresh UI history shows the same latest CLOSED row.
8. Keep `001_` screenshot sequence, DOM/hash receipts, restricted DEBUG logs,
   failed attempts and unchanged nine-DB/schema/Docker cleanup evidence.

## Quality and Non-Claims

Focused observer/orchestration/compatibility tests, existing period recovery and
facade regressions, actual isolated PostgreSQL through signed Compose, and HR
98% statement/96% branch floors remain required. Reuse unchanged image inputs
only after source/build/wheel comparison. Retain original image and Full Gate
source IDs; no new Full Gate or merged coverage is implied by this supplement.

Manager/group/ordinary-self/payroll role matrix, installed HR-effect ACK loss,
consistent backup/restore, AG observation, granular ADJUST delegation and public
password recovery remain outside this Slice. One supplement cannot grant A.9
or Stage B. Commit/push are not automatic.

## Installed Result and Retained Attempts

Installed r3 is PASS at the original admitted product image source `6f3dd32b`.
The executed working-tree harness is based on `496a9289`, with exact four-file
hashes, unchanged OCI/build/wheel inputs and original image identity retained in
`reports/quality/w80-ca00za9l-image-reuse-r3.json`. This is not a new image build
or a committed exact-head acceptance claim.

- Actual public AE/signed OA/EOS/HR and existing WC/worker composition:
  `reports/deployment/mybee-w80-ca00za9l-installed-period-reopen-r3.json`.
- Three linked revisions `CLOSED/REOPENED/CLOSED`, two capacity snapshots,
  unchanged 10,080-minute capacity, original rows and close semantic hashes.
- Real reason/acknowledgement dialogs, cancel-without-mutation, Tenant Admin and
  ungranted caller denials, missing inputs, foreign company, stale preview/target,
  changed replay and duplicate-close refusal all pass.
- Actual owner/worker restart, exact reopen/close replay and negative controls
  preserve identical rows. Existing history-source correction/retirement and
  current custodian revocation also pass; original native history stays intact.
- Nine public DB/schema snapshots unchanged, isolated schemas and Docker
  containers/networks/volumes zero:
  `reports/quality/w80-ca00za9l-installed-r3.db.json`.
- Twenty-five consecutive `001_` to `025_` PNGs in
  `reports/mybee/w80-ca00za9l-nex-hr-history-04f513294e85/`; includes desktop,
  real confirmation dialogs, mobile and post-restart history. DEBUG evidence:
  `reports/private/nex-hr-history-04f513294e85/`.
- Focused/compatibility/period regressions: 197 passed, one existing nonblocking
  Starlette deprecation warning; `reports/quality/w80-ca00za9l-focused-r2.xml`.
- Runner-only coverage: 95/95 statements, 22/22 branches;
  `reports/quality/w80-ca00za9l-runner-coverage-r1.json`. Not HR owner coverage.
- Ownership inventory: 2,163 files exactly once, zero resolved missing/duplicate;
  `reports/quality/parallel/w80-ca00za9l-ownership-r1.json`.
- Fresh strict HR owner Gate: 901 passed, no skips, five of five commands PASS;
  `reports/quality/w80-ca00za9l-nex-hr-r1.gate.json`. Statement coverage is
  3,280/3,297 = **99.48437973915681%**; branch coverage is 978/994 =
  **98.39034205231388%**. Existing 98%/96% floors are unchanged. Its separate
  `w80-ca00za9l-nex-hr-r1.db.json` confirms unchanged public/schema snapshots.

Failed r1 and r2 remain separate receipts with successful cleanup. R1 exposed a
harness assumption: history tenant/company bindings are in the response envelope,
not each projected row. The browser now validates the canonical envelope plus
row periods, with a contract regression. R2 completed desktop business commands
but failed mobile capture because the shared helper clicked `x=1000` outside a
390px viewport. The helper now focuses the actual page/dialog heading, without
fixed coordinates. No product contract, assertion, authority, timeout, permission
or coverage threshold was relaxed. R3 repeats the entire actual journey.

The optional H.4 hook extends only acceptance composition before the baseline
freeze. L independently proves the initial rows immutable first; H.4 then freezes
all three revisions and retains its final exact snapshot guard. Default H.4,
I.6, J and K compatibility regressions pass. The shared screenshot helper now
supports real dialogs and viewport-independent focus; no product UI was changed.

## Closure

`reports/quality/w80-ca00za9l-closure-r3.json` independently reconciles the actual
installed receipt, all four executed harness byte hashes, unchanged product/build
inputs, original image identity, database cleanup, raw HR coverage and screenshot
bytes. All 25 PNGs have consecutive numbering and valid signatures; 20 have
explicit DOM/hash receipts and five inherited path-only captures are independently
byte-hashed. No failed attempt is relabelled or overwritten.

Only parent row 11's installed explicit reopen/reclose boundary is CLOSED. D.7/E
unresolved/concurrent/correction proofs retain their original component scope.
Parent row 16's reopen screen gap is covered, not its ordinary employee/manager
role matrix. Manager/group/payroll/admin separation, installed HR-effect ACK-loss
distinction, consistent backup/restore and explicit AG observation remain open,
alongside the separately deferred granular delegation/password-recovery boundary.
Parent A.9 remains `NOT_GRANTED`; Stage B remains `BLOCK`.

The Repository Full Gate at `dd364a9e`/I.6 r5 is retained at its original source;
no new Full Gate or OCI build was run, no coverage was merged, and no lock,
permission or exclusion was changed. Ruff, new-file formatting, Node syntax and
`git diff --check` pass. No next Slice, commit or push was performed.
