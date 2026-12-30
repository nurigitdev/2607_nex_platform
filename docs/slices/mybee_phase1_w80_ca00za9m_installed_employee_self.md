# W80-CA00Z-A.9M Installed Employee Self-Service and Tenant Admin Isolation

- Date: `2026-12-30`.
- Status: `CLOSED_INSTALLED_SELF_AND_TENANT_ADMIN_ISOLATION`; parent A.9 `NOT_GRANTED`; Stage B `BLOCK`.
- Scope: ordinary employee SELF attendance/balance and Tenant Admin isolation;
  parent rows 13/16 subset only. Manager/group/payroll/Platform remain separate.
- No provider, product handler, migration, queue, worker or permission expansion.

## Product and Evidence Boundary

Reuse public Tenant user/directory/membership APIs, `ORDINARY_USER`, existing
delegable `hr:attendance:self:read`, OA Role/Group membership and session
invalidation, signed AE/HR/EOS authority, attendance self projection and Web.
The employee must not have an attendance operator/history-custodian profile.
Two distinct proven leave balances make accidental cross-employee disclosure
observable. Existing HR administrator may issue them via its public owner API.

Reuse H.4 independent historical source approval, G calendar/schedule/access/day
commands, actual owner/worker restart and immutable native/closed snapshots.
Generalize only test input population and add a pre-snapshot provisioning hook;
default one-employee source/setup behavior stays unchanged. The synthetic past
membership is input to actual independent review, never positive authority.

Only the already existing root/invitation **initial credential** bootstrap is
reused, after public creation of the new employee. No credential reset, manual
authority receipt, direct SQL business mutation or fabricated review is allowed.
Read-only bounded SELECT may observe actor/scopes, own day hashes, ledger and
immutable history. Changes in current OA rights never resurrect past rights.

## Acceptance

1. Publicly create an ORDINARY_USER, directory profile and current membership.
   Independently approve the two-person historical population through WC/EOS.
   Existing owner commands create actual schedules/access/day revisions/close.
2. Login before the explicit grant: SELF API is denied and its menu/URL is not
   accessible. Public Role/Group grants only SELF-read; current effective HR
   scopes must equal that single scope. No administrator title implies HR access.
3. Login with current authority and view the employee's actual past attendance,
   Korean dates, pagination, mobile layout and own proven balance. The HR
   operator's distinct balance/day hashes must not leak into the response/UI.
4. Extra employee/tenant/actor query parameters cannot override session identity;
   foreign company and unauthorized team/company roster/review/history/close,
   entitlement and administration actions are refused. Allowed self response
   fields exclude raw access records, reasons and authoritative owner receipts.
5. Actual owner/worker restart preserves own response hashes, two employee ledger
   rows and closed/native history. Replay existing owner ISSUE commands without
   adding effects; an ungranted employee cannot replay the operator's command.
6. Disable only the public OA Group membership, not the user: old sessions are
   invalid immediately; a fresh login succeeds but SELF is 403. Explicit regrant
   again invalidates the old session and a new login restores the same own data.
   Retain revision/replay/conflict receipts. No password recovery bypass.
7. Screens numbered `001_`, actual Playwright without network mocks, private
   DEBUG/DOM/hash evidence and nine-DB/schema/Docker zero residue are required.

## Quality and Non-Claims

Focused default/multi-population, observer and session/authority regressions;
actual signed isolated PostgreSQL/Compose; HR statement >=98% and branch >=96%.
Keep old locks, permission allowlists, exclusions and original image/Full source
IDs. Reuse images only after unchanged product/build/wheel proof. A new harness
PASS is neither an exact-head image rebuild nor a new Repository Full Gate.

Do not close manager/former-manager/group/payroll/Platform matrices, installed
ACK loss, consistent DR, AG observation or Stage B with this supplement. Parent
A.9 remains NOT_GRANTED pending its remaining matrix. Commit/push need a separate
user request.

## Implemented Source and Focused Verification

The runner publicly creates an ORDINARY_USER before the H.4 native-history
snapshot, then reuses invitation credential bootstrap for initial login only.
An optional H.4 hook and input-only population helper preserve one-person
defaults. G reuses its existing owner calendar/schedule/source/access/day calls
for that population. This profile also reconciles non-workdays without invented
access punches, providing enough real day rows for next/previous pagination.

The new browser phases implement self-only Role/Group assignment, distinct
owner-issued balances, self field whitelist/day-hash binding, desktop/mobile
pagination, current permission revocation and regrant. At M-r1 they remained
**unexecuted installed acceptance**, not PASS: r1 stopped earlier. The observer reuses K's
strict entitlement verifier with an explicit expected issuer separate from the
target employee; K's default actor==target behavior is unchanged.

| Check | Result and artifact |
|---|---|
| Focused/input/observer/H.4/K/L compatibility | 113 passed; `reports/quality/w80-ca00za9m-focused-r2.xml` |
| Existing G entry/guards/admission, I.6/J and AE period regression | 139 passed; `reports/quality/w80-ca00za9m-entry-regression-r1.xml` |
| Runner-only coverage | 100/100 statements, 14/14 branches; `reports/quality/w80-ca00za9m-runner-coverage-r1.json`; not owner coverage |
| Ownership inventory | 2,164 files exactly once, no resolved missing/duplicate; `reports/quality/parallel/w80-ca00za9m-ownership-r1.json` |
| HR owner floors | Reused L-r1 Gate: 901 PASS, 99.48437973915681% statement, 98.39034205231388% branch; original 98%/96% floors unchanged |
| Reuse and failure index | `reports/quality/w80-ca00za9m-blocker-r1.json`; unchanged HR owner/selected-test/quality-check byte hashes against `496a9289`; not a fresh M Gate or merged coverage |
| Source checks | Ruff, Node syntax, new-file format and `git diff --check` PASS |

## M-r1 Installed Blocker (Historical)

`reports/deployment/mybee-w80-ca00za9m-installed-employee-self-r1.json` is FAIL,
not partial acceptance. Original product images remain `6f3dd32b`; the executed
working-tree harness is based on `63e3a762`, with nine exact byte hashes and
unchanged product/build/wheel inputs in
`reports/quality/w80-ca00za9m-image-reuse-r1.json`.

Public Tenant/admin/organization/ordinary-user provisioning completed. The new
ordinary profile has no implicit HR scope. The existing four-copy concurrent
historical-source DRAFT creation returned **200, 200, 200, 409** for identical
document/revision IDs and the same owner-normalized payload hash:

```text
cf6f2150c08219ffc8a3197eed7a62af70724f8f5bd1247414f8ebd481caecde
```

The three successful responses have the same content hash. The fourth returned
`EA_DOCUMENT_CONFLICT`, detail `Document identity or revision conflicts`: the
repository's IntegrityError mapping, not its changed-semantics refusal.
Restricted EOS exchange evidence confirms all four identical inputs/statuses.

At M-r1's retained source, `SqlAlchemyEosElectronicApprovalDocumentRepository._create_draft()` in
`services/nex-eos/nex_eos/electronic_approval_documents.py` calls `_document()`
with FOR UPDATE before INSERT. A missing row has no row lock; there is no
identity-scoped transaction lock before this lookup. Concurrent absent-row
readers can reach INSERT together and an insertion conflict becomes a
non-retryable 409 instead of exact replay. This is a shared initial-create
concurrency gap, not a scenario-specific input or authority failure.

The original four-success assertion is intact. No retry-until-green, sequential
replacement, ignored 409, removed assertion or DB repair was used. No historical
approval/admission, multi-person attendance setup, self grant/read, revocation,
regrant or restart was reached in r1.

Four `001_`-`004_` provisioning/failure screens remain in
`reports/mybee/w80-ca00za9m-nex-hr-history-e33be071d80c/`; these are not successful
self-service screens. Restricted DEBUG logs remain in
`reports/private/nex-hr-history-e33be071d80c/`.
`reports/quality/w80-ca00za9m-installed-r1.db.json` confirms all nine public/schema
snapshots unchanged, isolated schemas and Docker containers/networks/volumes zero.

## M-r1 Corrective Recommendation (Historical)

At M-r1, the recommendation was to separate **A.9M-A: Generic Electronic Approval
Draft Creation Concurrency Closure** before resuming M. That corrective was not
part of the M-r1 run. Its subsequent source/DB verification is recorded below.

1. Inspect existing EOS transaction-scoped advisory-lock patterns in account
   catalog/legal-entity/accounting-period repositories and reuse the established
   approach. Do not call a company-specific helper with a wrong resource scope.
2. Serialize by normalized `(tenant_id, document_id)` before the absent-row
   lookup. Preserve current owner/content checks, row locks, catalog admission,
   projection and the header/revision transaction.
3. Exact concurrent requests must return the same single header/revision.
   Changed payload, another requester and revision-identity collision remain
   denied. Never treat arbitrary IntegrityError as successful replay.
4. Add deterministic actual PostgreSQL concurrency, changed input, cross-Tenant,
   rollback/reconnect and restart/replay coverage. SQLite/timing luck is not proof;
   preserve financial/non-financial/cancellation/history compatibility.
5. No new table, queue, process, migration or API/OpenAPI/immutable-lock rewrite
   is expected. Product changes require affected-owner verification and a real
   source-bound rebuilt EOS/Compose image before installed acceptance.
6. After that separately reviewed corrective, replay this same M journey with
   the four-copy assertion intact; close only the parent subset actually proved.

M-r1 closes no parent row. Manager/group/payroll/Platform, ACK-loss, DR/AG and other
parent gaps remain open. At M-r1, no fresh HR Gate, Full Gate, product patch,
image rebuild, commit or push was performed. Source-identical L HR Gate evidence
keeps its original identity and unchanged 98%/96% floors/exclusions.

## A.9M-A Source Follow-Up (2026-12-31)

[Generic draft concurrency corrective](mybee_phase1_w80_ca00za9ma_electronic_draft_concurrency.md)
adds the existing EOS transaction-scoped advisory-lock pattern before the absent
header lookup. The product change is 17 added lines in one owner repository;
API, migration, immutable admission and authority boundaries are unchanged.

Actual OA/WC/EOS PostgreSQL component tests prove four simultaneous exact
requests return one identical header/revision, plus changed-input rejection,
tenant isolation, atomic rollback, lock timeout, reconnect and separate-process
replay. Existing history approval and four-owner cancellation/HR-consent
compatibility pass. This is source/DB proof, not signed Compose or employee SELF
acceptance. Fresh EOS Gate passes 4,064 tests at 96.7829607854013% statement and
94.15774099318404% branch. Fresh HR Gate passes 901 tests at
99.48437973915681% statement and 98.39034205231388% branch, preserving 98%/96%
floors. `reports/quality/w80-ca00za9ma-closure-r1.json` binds both Gates and the
actual-DB receipts to the executed working-tree byte hashes based on `63e3a762`.

At the M-A source checkpoint, the retained installed EOS image `6f3dd32b` did
not contain this fix. M remained blocked until reviewed clean-source image promotion and the same installed M
journey, with its four-success assertion unchanged. Original M-r1 receipts,
failure screens and cleanup remain authoritative; at that checkpoint no parent
row was closed.
No new image, installed journey, Repository Full Gate, commit or push is claimed
by M-A's source/PostgreSQL closure.

## Installed Resume and M-B Entry (2026-12-31)

Clean commit `51fc6462` produced ten canonical images and a packaged AE runtime:
`reports/deployment/mybee-w80-ca00za9m-r2-oci-image-build.json` and
`reports/deployment/mybee-w80-ca00za9m-r2-ae-runtime-image.json`, both PASS.
`reports/quality/w80-ca00za9m-image-promotion-r2.json` confirms the EOS repository
file inside the image matches source. Actual Compose inspection matches EOS
image `sha256:0d75b59a46791e7e3914cc921adb115e326b33b10c346b50906ac1383eb95c65`
and its `51fc6462` revision label. Old `6f3dd32b` image receipts are unchanged.

M-r2 passes the original four-copy concurrent creation and independent approval,
then fails a new harness expectation using the menu name instead of H1
`작업 공간`. M-r3 passes that boundary but expects 403 for an administrative
scope denial whose existing AE contract is `401/TOKEN_SCOPE_MISSING`. Both
expectations are aligned strictly, with a successful SELF read immediately
after the administrative denial. Focused/authentication regression: 104 PASS;
existing Workspace/router React regression: 35 PASS. No API denial is ignored.

M-r4 reaches distinct own balances, pagination/mobile, actual owner/worker
restart and old-session invalidation, with 19 numbered screens. Its FAIL receipt
retains the subsequent login-helper timeout; DEBUG evidence shows new login is
200/ACTIVE with no HR scopes, while Web still admits SELF menu/direct URL.
This is the [M-B navigation-authority corrective](mybee_phase1_w80_ca00za9mb_self_navigation_authority.md),
not a reason to force a browser destination or grant implicit HR permissions.
Every r2/r3/r4 `.db.json` confirms nine public/schema inventories unchanged and
Docker zero residue. No installed SELF or parent row is closed by these FAILs.

M-B source verification passes the Node/React/Python compatibility suites and
canonical Web Slice Gate. The user approved local commit, canonical image
rebuild and the same installed M replay, without push. Its explicit SELF guard
does not alter OA grants, HR APIs, login return-route semantics or any database.

## Final Installed As-Built (M-r5, 2026-12-31)

Status: PASS at clean source `e44f31ca7d35455e68e43267f6ed9d321a117501`.
M-B was committed locally under the user's approval; no push was performed.
Ten canonical images plus the packaged AE runtime were rebuilt with existing
builders and admitted by digest. These are new receipts, not relabelled old
images or old Full Gate results:

- `reports/deployment/mybee-w80-ca00za9m-r5-oci-image-build.json`.
- `reports/deployment/mybee-w80-ca00za9m-r5-ae-runtime-image.json`.
- `reports/quality/w80-ca00za9m-image-promotion-r5.json`: actual EOS file hash.
- `reports/quality/w80-ca00za9m-running-images-r5.json`: running Web/EOS image
  IDs and revision labels match the admitted release; no environment recorded.
- `reports/deployment/mybee-w80-ca00za9m-installed-employee-self-r5.json`: actual
  signed Compose/OpenBao/RustFS/PostgreSQL/public-AE/real-browser PASS.
- `reports/quality/w80-ca00za9m-installed-r5.db.json`: source hashes unchanged,
  nine public row/schema inventories unchanged and zero runtime residue.
- `reports/quality/w80-ca00za9m-closure-r5.json` and
  `reports/quality/w80-ca00za9mb-closure-r5.json`: independent read-only indices.

| Acceptance | Installed M-r5 proof |
|---|---|
| Real public provisioning | ORDINARY_USER, directory/current membership and two-person historical population; actual independent WC/EOS review, no positive authority injection |
| Generic concurrency | Four simultaneous history DRAFT POSTs are 200 with identical response hashes; changed content remains 409 |
| Least privilege | No implicit HR scope, explicit SELF-only Role/Group grant, no SELF menu/direct URL before grant; operator/admin/other-company/organization APIs remain denied |
| Own-data projection | Two employees, 30 days each/60 latest day rows; separate 120/240-minute owner-issued balances; session identity overrides supplied query identities; strict field whitelist |
| Real Web | Desktop first/second page, mobile, no operational menu/actions or raw owner evidence; numbered screenshots |
| Restart/replay | Actual OA/AE/WC/EOS/HR and existing worker restart; identical own-data/ledger observations, exact ISSUE replay without new effects |
| Revocation/regrant | Old session invalid, new login ACTIVE without SELF but menu/direct URL/API denied; explicit regrant invalidates the old session and restores the same own data |
| Immutable history | Source rejection/correction/retirement and current custodian revocation; original native history and closed snapshots remain unchanged |
| Cleanup | All nine DB inventories unchanged; zero isolated-schema/container/network/volume residue |

Screens: `reports/mybee/w80-ca00za9m-nex-hr-history-f37f674821f5/`, consecutive
`001_` through `027_`. All 27 PNG signatures/bytes/hashes are checked; 22 have
explicit per-capture DOM/hash receipts. The other five retain legacy G capture
semantics and are not relabelled as explicit DOM/hash records. Mobile own-data
screen was visually inspected. Restricted DEBUG/API/manifest evidence remains
in `reports/private/nex-hr-history-f37f674821f5/`.

HR source, shared code, all 43 HR-selected test files and quality logic are
unchanged against the M-A Gate: 901 PASS, statement 99.48437973915681%, branch
98.39034205231388%, original 98%/96% floors. The closure records selected-test
hashes and critical-source equivalence. This is bounded reuse, not a new HR
Gate or merged coverage. Changed Web verification remains Node 459, React 297,
Python compatibility 104 and canonical Web Gate 298 PASS.

M and M-B close only the ordinary SELF/Tenant Admin isolation subsets of rows
13/16. Installed manager/former-manager/group/payroll/Platform matrices,
installed ACK-loss, consistent DR and explicit AG HR observation remain open.
Parent A.9 remains NOT_GRANTED and Stage B remains BLOCK. No DGX/provider was
contacted or Repository Full Gate re-executed. At the M-r5 verification checkpoint,
final closure documentation was not included in the image-source commit. Later
documentation commit/synchronization does not change installed receipt identities.
