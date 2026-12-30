# W80-CA00Z-A.9M-B Self-Service Navigation Authority and Re-Login Return Route Closure

- Date: `2026-12-31`.
- Status: `CLOSED_INSTALLED`; M's installed SELF subset `CLOSED`; parent A.9 `NOT_GRANTED`; Stage B `BLOCK`.
- Authorization: minimal fix, verification, local commit, image build and the
  same installed M replay approved; no push, OA expansion or database change.

## Source-Backed Entry

M-A's product fix is present in the clean `51fc6462` canonical release and
verified inside the EOS image. Installed M-r2/r3/r4 preserve their FAIL receipts
and nine-database/Docker zero residue. All pass four-copy DRAFT creation and
independent history approval; r4 also reaches self-only grants, desktop/mobile
pagination, actual owner/worker restart and old-session revocation.

Two harness expectations were aligned to existing contracts without relaxing
denial: Workspace's H1 is `작업 공간`, not its menu label; AE's existing browser
scope guard returns exact `401/TOKEN_SCOPE_MISSING`. A successful SELF read
immediately after that administrative denial distinguishes missing scope from
an expired session. Focused authentication/harness regression: 104 PASS; existing
Workspace/router React regression: 35 PASS. These are not installed closure.

M-r4's last login is HTTP 200 with ACTIVE employee identity, no HR scopes and
only the employee role. API evidence proves OA revocation and login are correct.
At M-r4, `allowedApplicationViews()` admitted `attendance` for every
authenticated session, unlike its explicit operations guard. Node invocation of
the actual policy confirms an empty-SELF-scope employee gets both view and menu.
The login route preserves its original `/attendance` destination, so the shared
login helper cannot observe Workspace. Removing that destination or forcing a
browser navigation would conceal the missing UI authority guard.

## Frozen Minimal Change

1. Add explicit SELF admission using current `hr:attendance:self:read` in the
   existing application-shell policy; no role-name or operator/admin fallback.
2. Derive both menu and direct-route admission from the existing allowed-view
   projection. Reuse `ProtectedShell`'s Workspace redirect; preserve login's
   requested-route behavior and backend authorization.
3. Keep SELF and operations authority independent: operations-only scope may
   show operations without SELF; SELF-only scope cannot show operations.
4. Prove anonymous/expired, ordinary/Tenant Admin, SELF-only, operations-only,
   revoked and explicitly restored cases. Preserve valid requested-route login
   and interaction recovery behavior.
5. Strengthen installed M's missing-scope and revocation checks for both SELF
   menu and direct URL. Do not skip fresh login or regrant, invent authority,
   change status assertions to arbitrary failure, or remove the four-copy test.
6. Preserve OA/HR/EOS APIs, permissions, schema, immutable locks, queues, worker
   topology, HR source and 98%/96% floors. Current HR Gate reuse requires owner,
   selected-test and quality-source equivalence, not merged coverage.

## Validation and Image Boundary

Run Node navigation/security contracts, React application/router/attendance
tests and existing Python M/H.4/K/authentication regression. Commit reviewed
source locally, then use existing canonical builders and digest-bound Compose
admission. Preserve every old image/source/FAIL identity; no registry push.

Resume the same public M journey: explicit SELF grant, two distinct balances,
own-data/field whitelist, pagination/mobile, real owner/worker restart, exact
ISSUE replay, current group revocation, active-user login without SELF, explicit
regrant and immutable native/closed snapshots. Store `001_`-numbered PNGs,
private DEBUG evidence, source/image receipts and nine-database zero residue.
Only actually proved ordinary SELF/Tenant Admin isolation subsets may close;
manager/group/payroll/Platform, ACK-loss, DR/AG and parent A.9 remain separate.

## Source Verification

The product change is six added lines in `src/applicationShell.js`: a current
SELF-scope predicate and one existing allowed-view filter. `ProtectedShell`,
LoginPage, SessionProvider, APIs, HR source and all backend authority are unchanged.
The installed runner now checks SELF menu/direct URL before explicit grant and
after revocation, in addition to the unchanged operations, API and replay checks.

- Node suite: 459 PASS, `reports/quality/w80-ca00za9mb-node-r1.xml`.
- React suite: 297 PASS across 55 files, two workers;
  `reports/quality/w80-ca00za9mb-react-r1.xml`.
- Python M/H.4/K/browser-auth/session compatibility: 104 PASS,
  `reports/quality/w80-ca00za9mb-focused-r2.xml` (final source).
- Canonical Web Slice Gate: 298 PASS and four/four commands complete; contract,
  Golden-journey and product-dependency validation PASS;
  `reports/quality/w80-ca00za9mb-web-r1.gate.json`.
- HR owner, its 43 selected tests and quality code remain unchanged against the
  retained M-A Gate (99.48437973915681% statement/98.39034205231388% branch).
  Neither owner coverage nor old Full Gate results are merged or relabelled.
- TypeScript no-emit, Ruff, new-test formatting and diff checks PASS.

The first navigation-only check found a stale per-role view-count literal;
the metadata-only assertion now derives its count from the actual allowed-view
inventory. Dedicated SELF/operations/role-denial tests independently verify the
policy, while identity/roles remain excluded from shell-summary output.
At the source-verification checkpoint, installed M closure was pending image
promotion and complete same-journey replay. None of r2/r3/r4 is reclassified as PASS.

## Installed Closure

Approved local commit `e44f31ca` was rebuilt with existing canonical builders,
including the corrected Web policy and unchanged EOS lock. Actual Web/EOS image
IDs/revision labels match the new release, and the unchanged public M journey
passes as M-r5. In particular, fresh login without the revoked SELF scope now
uses the existing denied-route redirect to Workspace; it does not bypass login
return state or add an implicit grant. Explicit regrant restores the same own
data, while old sessions stay invalid and operations authority stays separate.

`reports/quality/w80-ca00za9mb-closure-r5.json` binds the source QA above to
`reports/quality/w80-ca00za9m-closure-r5.json`: 27 numbered screens, 60 day rows
for two employees, actual restart/replay, immutable history and nine-DB/runtime
zero residue. Retained HR coverage is 99.48%/98.39% at identical owner/test/quality
bytes, not merged or newly measured coverage. No API/schema/admission lock,
permission, queue, worker, backend login or HR change was made. No provider,
Repository Full Gate or remote push occurred during installed verification.
Subsequent documentation commit/synchronization is outside those receipt claims.
