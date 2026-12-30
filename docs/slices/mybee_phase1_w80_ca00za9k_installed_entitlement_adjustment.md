# W80-CA00Z-A.9K Installed Entitlement Adjustment and Conservation Acceptance

- Date: `2026-12-30`.
- Status: `CLOSED_INSTALLED_MANUAL_ADJUST_SUBSET`; parent A.9 `NOT_GRANTED`; Stage B `BLOCK`.
- Entry: J-r3 closes row 5. This Slice closes only row 9's installed manual ADJUST gap.
- Provider: none. New product handlers, tables, queues, workers or locks: none.

## Source-Backed Boundary

Reuse public AE `HR_LEAVE_ENTITLEMENT.ISSUE/ADJUST`, the signed HR service client,
HR `HrEntitlementCommand/Result`, current EOS employee/company resolution, fresh
OA authorization, and the existing append-only receipt/leave ledger. A manual
adjustment is an explicit `MANUAL_HR_OWNER_DECISION`, not a fabricated WC or NSL
approval. Its existing HR scopes and positive/negative conservation rules stay
unchanged. Historical receipt authority must never authorize a new/replayed
command after current permission is revoked.

Reuse H.4 public provisioning, independently reviewed historical source, real
owner/worker restart, closed-month/native-history checks and nine-DB cleanup.
Reuse I.6/J browser sessions, screenshots and bounded read-only SELECT. Use the
existing self-attendance projection to view current balances while selecting
the already admitted past attendance period; do not bypass period completeness.

## Acceptance

1. Tenant Admin and an ungranted employee cannot ADJUST. The existing approved
   `ATTENDANCE_ADMINISTRATOR` provisioning profile is reused; generic Role
   delegation of the protected ADJUST scope remains forbidden.
2. The existing HR operator publicly ISSUEs and ADJUSTs the five previously
   admitted leave classes. An ungranted employee cannot ISSUE. Corrections reference
   actual owner-returned event IDs, not test-authored authority or ledger rows.
3. Create/replay identity is bound to actor, tenant, company, employee, class,
   period, source, policy and quantity. Exact command replay is stable; changed
   content conflicts. Non-HR replay is denied; another authorized actor's semantic
   conflict remains existing component evidence, not a new installed claim. Three
   bounded concurrent copies of each accepted command yield one winner and two identical replays,
   with only one stored receipt/event pair.
4. Overdraw, missing prior authority, foreign company and identity/authority body
   injection are refused. Capture typed errors and prove zero appended rows.
   Body tenant rejection is not relabelled as a complete cross-Tenant role test;
   reuse the existing installed cross-Tenant administration negative separately.
5. Read-only SELECT verifies immutable opening rows, exactly one receipt/event
   per accepted command, signed quantities/prior links, owner authority hash,
   scope and command binding. Public self balances equal opening plus corrections,
   with no negative or reserved balance in this adjustment-only profile.
6. Real owner/worker restart and exact/changed replay preserve rows and balances.
   Publicly suspending the HR account invalidates the old session, prevents old
   receipt/new-command admission and denies credential login. Explicit public
   reactivation restores account state only: old sessions remain revoked and
   credentials must remain `PASSWORD_RESET_REQUIRED`. Login with the existing
   password is still denied; no direct DB credential repair is permitted.
7. Number PNGs from `001_`, retain DOM/hash/private DEBUG evidence and all failed
   attempts, and prove all nine public DB snapshots and Docker resources restored.

Fixtures supply input only; business mutation uses Web/public AE. Existing root
and invitation credential bootstrap remains explicitly separate. No direct SQL
business mutation, authority fixture or product scenario branch is permitted.
Dedicated entitlement editing UI is not added, and HR self-view evidence does
not close the broader employee/manager/group/payroll/admin role matrix.

## Quality and Closure

Run focused orchestration/input/observer regression and existing entitlement
authority/ledger/facade tests. Preserve HR 98% statement/96% branch floors and
ownership exact-once selection. Reuse unchanged admitted OCI/product inputs and
the original source-bound Full Gate only after equivalence checks; no relabelled
build or merged coverage. If product changes are needed, stop for a separately
scoped corrective and fresh product verification before claiming installed PASS.

Manager/group visibility, reopen/reclose, broader roles, installed ACK loss,
consistent DR and AG observation remain outside this Slice. Parent A.9 and
Stage B cannot be granted by this one supplement. Commit/push require a user
request separate from this evidence record.

## Approved Scope Reconciliation and Deferred Delegation

Installed r1 stopped at `oa.tenant_authorization_forbidden`/403 when the harness
tried to delegate `hr:leave-entitlement:adjust` through a new generic Role.
`tenant_authorization_administration._require_delegable_scopes` deliberately
restricts such delegation, while `human_authority_profiles` already provisions
the approved attendance administrator. The failed report is retained as
`reports/deployment/mybee-w80-ca00za9k-installed-exceptions-r1.json` (its original
filename), with failure and zero-residue receipts. No alias is relabelled PASS.

The user explicitly approved reusing the existing HR profile and validating
adjustment/conservation/replay/suspension/reactivation. The OA allowlist, profile
grants and product handlers remain unchanged. ADJUST-only delegation and grant
revocation on an otherwise active user are deferred to a separately reviewed OA
policy contract; account suspension is not claimed as that granular proof.

Source audit also confirms that reactivation deliberately does not restore the
credential to ACTIVE. OA has an internal password-change contract, but no public
AE/Web password-recovery entry was found. Do not add/reset credentials through a
test backdoor. This UI/facade recovery boundary remains a separate follow-up.
The optional H.4 `after_history_hook` runs the lifecycle negative only after all
existing source retirement/restart checks; the remaining native/closed snapshot
guards still run afterward. Default H.4/I.6/J behavior is unchanged. This is
acceptance-harness composition, not a new runtime lifecycle or process.

## As-Built Acceptance

Installed r4 is PASS at the existing admitted OCI image source `6f3dd32b`.
The working-tree harness is based on `71a3b119`; its four executed harness file
hashes, dirty-worktree status and unchanged product/build/wheel inputs are recorded
in `reports/quality/w80-ca00za9k-image-reuse-r4.json`. The optional H.4 hook and
existing-default compatibility test are the only changes to shared test plumbing.
No product handler, grant allowlist, schema, queue, worker, threshold or immutable
admission changed. Do not call this a new committed exact-head image build.

| Check | Actual result and retained artifact |
|---|---|
| Installed signed/public path | `reports/deployment/mybee-w80-ca00za9k-installed-entitlements-r4.json`, PASS; actual OA/AE/WC/EOS/HR, current authority and public AE mutations; no DGX |
| Manual entitlement effects | Five distinct opening inputs and ten signed-quantity corrections; 15 immutable receipt/event pairs |
| Concurrency/idempotency | Three concurrent copies per accepted command, exactly one winner and two stable replays; no duplicated source or event |
| Negative controls | Tenant Admin/ungranted caller, changed request, overdraw, missing prior event, foreign company and identity/authority body injection refused; final rows remain exactly 15 pairs |
| Projection | Existing self-attendance page shows five current balances: opening plus 120 minus 60 minutes, with zero reserved; past attendance data uses independently approved history, not bypassed completeness |
| Restart | Actual owners/workers restart, exact replay and changed-content refusal; identical ledger/receipt snapshot and original opening rows |
| Current authority | Public suspension denies historical replay/new command and old/new login; public account reactivation does not revive old sessions or credentials; bounded SELECT proves `PASSWORD_RESET_REQUIRED` |
| Native/closed history | Existing H.4 source rejection/correction/retirement and closed-month/native-history guards still PASS after the late lifecycle check |
| Focused harness compatibility | 104 passed; `reports/quality/w80-ca00za9k-focused-r6.xml` |
| Existing entitlement/facade/owner-authority contracts | 107 passed; `reports/quality/w80-ca00za9k-entitlement-regression-r1.xml`; component evidence, not installed trust |
| Runner coverage | 127/127 statements, 16/16 branches; `reports/quality/w80-ca00za9k-runner-coverage-r5.json`; not merged into repository coverage |
| Fresh strict HR owner Gate | 901 passed, five commands complete; statement 99.48437973915681%, branch 98.39034205231388%; original 98%/96% floors maintained; `reports/quality/w80-ca00za9k-nex-hr-r1.gate.json` |
| HR Gate PostgreSQL isolation | `reports/quality/w80-ca00za9k-nex-hr-r1.db.json`, all public/schema snapshots unchanged; component fixtures stay component |
| Full ownership inventory | 2,162 files exactly once, zero missing/duplicate; `reports/quality/parallel/w80-ca00za9k-ownership-r2.json`; no manifest relaxation |
| Screens | 31 consecutive `001_` to `031_` PNGs, 26 structured DOM/hash receipts plus five inherited path-only captures independently byte-hashed |
| Installed cleanup | Nine test DB public row/schema snapshots unchanged; zero isolated schemas/containers/network/volumes; `reports/quality/w80-ca00za9k-installed-r4.db.json` |
| Derived evidence index | `reports/quality/w80-ca00za9k-closure-r4.json`, PASS; row-9 installed manual ADJUST CLOSED, parent NOT_GRANTED/B BLOCK |

Screens: `reports/mybee/w80-ca00za9k-nex-hr-history-694d8c2b8677/`.
Restricted DEBUG evidence: `reports/private/nex-hr-history-694d8c2b8677/`.
This is a five-owner HR/public-API journey, not an IA generation, AG observability
or nine-running-owner proof. HR self-view is not the complete ordinary-employee,
manager, group, payroll and administrator role matrix.

Failed r1/r2/r3 and all cleanup receipts remain preserved. R1 exposed the
non-delegable-scope policy and prompted the explicit user decision above. R2 was
a harness assumption about a nonexistent user-list table; the real organization
membership table is used instead. R3's broad label matched the login section
instead of the input; the canonical login input names fix it. Product checks,
timeouts, authority, replay expectations and coverage exclusions were not weakened.

The fresh HR Gate is separate from the retained Repository Full Gate at
`dd364a9e`/I.6 r5. No new Full Gate, image build or merged aggregate coverage is
claimed. Remaining manager/group roles, reopen/reclose, broader privacy/self UI,
installed ACK-loss distinction, consistent DR and AG observation remain open.
ADJUST-only delegation and public password recovery are separately deferred and
are not silently counted as complete by account suspension/reactivation. No next
Slice, parent closure, Stage-B entry, commit or push was performed.
