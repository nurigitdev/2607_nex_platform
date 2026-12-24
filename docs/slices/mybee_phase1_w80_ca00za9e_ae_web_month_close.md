# W80-CA00Z-A.9E Roster-Bound AE/Web Attendance Review

- Status: `CLOSED_SOURCE_AND_PROTECTED_COMPONENT_AFTER_A9EA`.
- Entry: D.1-D.7 closed at `342a9032`; source work date `2026-12-24`.
- Reuse HR authenticated owner client, projection/day/close repositories and
  confirmed close/reopen engine; reuse AE session/service admission and Web UI.
- No migration, table, queue, process, fixture authority or direct owner DB access.
- HR floors remain statement `98%`, branch `96%`.

## Implementation Order

1. Restricted EOS current employee/company context using existing OA and EOS
   repositories; HR validates that context and historical roster before querying.
2. Scope/interval filters apply before projection pagination. TEAM never reads
   company totals, close history, leave balances of others, raw events or reasons.
3. AE derives tenant/actor/action from the current session. Strict typed period
   commands admit explicit preview hash, latest close ID, operation ID and reason,
   never Browser authority/roster receipts. HR rechecks owner authority.
4. Web derives company and employee labels from owner data, separates team review
   from company close, uses explicit confirmation and invalidates stale preview.
5. Focused tests, actual owner PostgreSQL/public AE component flow, real Playwright
   rendering with numbered evidence, strict HR and affected regression Gates.

## Acceptance Boundary

Component/focused fixtures may author inputs or isolate failure paths only. A
mocked browser test is not installed evidence. The protected browser acceptance
must use real AE/HR/EOS/OA services and database repositories, not route mocks.
Compose/OCI, signed installed trust and least-privilege runtime remain `.9F`;
parent A.9 installed Full Gate and Stage-B entry are not granted by this Slice.

## Product Implementation

EOS `ORGANIZATION.ATTENDANCE_CONTEXT.RESOLVE` reuses current OA authorization,
employee profile, primary organization/company mapping and existing repositories.
Only HR's already restricted service identity may call it. HR validates actor,
tenant, scope/action, timezone and bounded authorization lifetime. Public context
contains company code/name and minimal employee labels, not an authority receipt.
The Project-application company directory is deliberately not reused because it
requires Project creation authority and exposes a different company selector.

HR `AuthenticatedAttendanceReview` obtains every roster page from the existing
strict owner client. SELF is bound to the session actor; TEAM uses existing EOS
historical/current leadership resolution. COMPANY review and company close
history have separate explicit scopes. Authorized employee/date interval filters
run before DISTINCT/latest revision, count and pagination in the existing day
projection source. A team-only principal cannot query company totals/history or
select an outsider. Source completeness, renewal, revocation, body/tenant
conflict, dependency outage and malformed selectors remain fail-closed.

AE adds strict shared period selectors and separate preview/close/reopen
commands, forwarding only session-derived tenant/actor and operation-specific
scope. The HR period engine remains the single authority/transaction boundary.
Public responses bind selector/actor/operation, validate preview conservation,
and whitelist employee capacity/decision fields. Browser receipts, policy hashes,
rosters, employee override and missing confirmation cannot become authority.

The shared period base is extracted without changing HR's existing command
shape; HR retains its import compatibility alias. Display names are presentation
metadata and are excluded from attendance business hashes. A focused replay test
proves that changing only the returned label does not append another day revision.

Web derives the legal entity and employee selector from owner projections; no
UUID company entry is required. It separates team review from company closing,
keys caches by session and selector, paginates review/history independently and
uses Korean date/time presentation. Close requires preview, a review checkbox
and explicit confirmation. Reopen first resolves the latest close and requires
a reason. Stale preview/authority clears confirmation; unavailable-response retry
retains the same operation ID. Invalid/empty dates withdraw the old preview.
No new correction-writing shortcut bypasses the existing electronic approval,
WC routing or SoD boundary.

The reopen reason limit is aligned with the existing typed `1000`-character
contract; other identity limits remain `160`. No stored history is rewritten.
Deployment profile work must grant employee SELF-read and operator preview/
close/reopen explicitly as appropriate; E does not silently expand existing OA
memberships or infer company permissions from TEAM authority.

## Verified Evidence

| Verification | Result |
|---|---|
| Final strict HR owner Gate | PASS; 575 selected cases; 99.40% statement / 98.70% branch; 5/5 commands; 153.929s |
| Strict HR owner Gate before final label-hash exclusion | 574 passed, 0 skipped; 99.40% statement / 98.70% branch; 5/5; 228.435s |
| Final label-hash / authority / capacity / close focused regression | 89 passed |
| Final public AE and four-owner PostgreSQL, including Playwright | 2 passed, 0 skipped; 30.06s |
| Actual team SQL isolation supplement | 1 passed; outsider excluded before total count |
| Final Web React closure with 2 workers | 53 files / 272 passed; 40.38s |
| Final attendance client/page tests | 13 passed |
| Web typecheck and production build | PASS; existing bundle/module-directive warnings remain |
| Canonical OpenAPI validation | PASS; 310 schemas, 325 examples, 262 negative examples, 11 APIs |
| Source authority/effect audit | PASS; 17 bindings, 0 issues; Stage B remains BLOCK |
| Checkpoint ownership inventory (not Gate execution) | 1982 files, 0 missing, 0 duplicate |
| AE admission/attendance focused matrix | 57 passed / 4 failed: existing immutable READ OpenAPI binding |
| Full EOS owner Gate | PASS; 3625 passed, 93 opt-in skips; 96.73% statement / 94.12% branch; 5/5 commands; 762.126s |
| Full AE owner Gate | FAIL; 8218 passed, 60 opt-in skips, 7 failures; 1461.423s; no downstream Gate command ran |
| AE inventory/attendance after count reconciliation | 23 passed, 0 skipped; two count failures corrected without changing admission assertions |

The full AE run measured 96.25% statement / 94.03% branch, but is **not** a
coverage/Gate PASS because its test command failed. Two failures were a stale
owner-operation count (147 vs 148). That test now independently enumerates unique
canonical OpenAPI operation IDs rather than hardcoding the growing inventory;
all other frozen counts remain unchanged. The other five failures are the
immutable READ admission/release boundary below. No failing test was excluded.

Durable receipts are under `reports/quality/`:

- `w80-ca00za9e-hr-final-gate.json` and `w80-ca00za9e-hr.json`;
- `w80-ca00za9e-eos-gate.json` and `w80-ca00za9e-eos.json`;
- `w80-ca00za9e-ae-initial-fail-gate.json` and `w80-ca00za9e-ae.json`;
- `w80-ca00za9e-inventory-reconciliation.xml` and `w80-ca00za9e-ae-focused.xml`;
- `w80-ca00za9e-playwright.xml` and `w80-ca00za9e-playwright-final.log`;
- `w80-ca00za9e-web-react-final-closure.log`,
  `w80-ca00za9e-web-focused-closure.log`, `w80-ca00za9e-web-typecheck.log`
  and `w80-ca00za9e-web-build-final.log`.

The final HR selection is recorded separately in `w80-ca00za9e-hr-collection.log`
(575 cases). Gate `test_count` is the number of selected files, not case count.
The earlier HR receipt is retained instead of overwritten.

Actual protected cases verify DB/role identity and migration replay before
isolated schema creation (OA 24, WC 17, EOS 83, HR 10 migrations). Product writes
use existing owner services/APIs; direct SQL in the harness is SELECT evidence.
Eight concurrent public close calls yield one close. Reconnect/replay returns
that decision; reopen is explicit and idempotent. Current OA revocation and
cross-company/body-tenant attacks are denied. A real outsider row is visible to
company review and absent from team count/list/selector. Every owner schema has
zero residue after teardown. No superuser/installed trust claim is made.

Browser evidence: `reports/mybee/w80-ca00za9e-attendance-review/receipt.json`,
with seven `001_`-prefixed PNGs, SHA-256, viewport and request-path receipts.
The browser uses actual AE HTTP and actual OA/EOS/HR repositories, no Playwright
route mocks. Owner HTTP forwarding is in-process ASGI and identity bootstrap uses
test JWTs: this is protected component acceptance, **not Compose/TLS installed E2E**.
Every capture follows a DOM assertion; close/reopen captures wait for the actual
new history revision and completed refresh, not merely a success message.
The final run includes the context-recovery retry change, label-only replay
protection and the reopen reason limit alignment. Desktop and mobile captures
were visually inspected; tables retain their internal horizontal scrolling
without page-level overflow.

Early failures are retained, not relabelled: the first HR Gate failed OpenAPI
flow-scalar quoting after all tests/coverage passed; modal capture initially
asserted an accessibility-hidden background H1; the team harness initially used
an incorrect table name. All are corrected and independently reverified. The
unbounded-worker Web run had six existing 5-second timeouts; the complete bounded
2-worker run passes without changing timeout values or test expectations.

## Admission Boundary And Subsequent Closure

The following failure was the E checkpoint before re-admission. It is now
resolved by [A.9E-A](mybee_phase1_w80_ca00za9ea_attendance_contract_admission.md):
new READ admission v3, manifest v5, signed release metadata v12, registry file
v13 and runtime/coordinator admission/activation v13. All previous bytes and
18 Skill identities remain unchanged. Current AE owner Gate passes 8249 tests
(60 existing opt-in skips), all 6 commands, at 96.25%/94.03%. Strict HR Gate
passes 575 tests without skips at 99.40%/98.70%. E is CLOSED at source/protected
component level; `.9F` and parent installed acceptance remain required.

The existing C-C READ artifact set binds the **entire** canonical EOS OpenAPI
file. Adding the restricted context endpoint and minimal roster display label
correctly changes those bytes. Existing immutable admission and signed-release
verification consequently reject `contracts/openapi/nex-eos.openapi.yaml` with
`M1_ARTIFACT_HASH_MISMATCH`; old builders also refuse reproducibility/write drift.
This is an effective protection, not permission to replace a stored digest.

The existing admission records EOS OpenAPI SHA-256
`20a3e9e1362431998a4a2f38bf4aae3bfbf9a04ef18dd2c271fefcb516e15f43`;
this source tree has
`7d4d60b6f6d599991deaf8abc619d7e5a9c4bfd6e49ea29ab2c8ac8dcb5b22f1`.
The old admission remains
`deployment/locks/ae-mybee-w80-ca00yb7-organization-read-artifact-admission.v2.json`.

Reproduced failures in
`tests/test_ae_mybee_w80_ca00za9cc_contract_admission.py`:

- existing admission no longer equals a build against the changed canonical file;
- existing signed release cannot load the changed file as its admitted bytes;
- old admission/release builder checks reject the drift.

No immutable lock, manifest, NSL source/artifact, registry, signature, compiler,
wheel or strict verifier has been rewritten or relaxed. No new HR NSL activation
is implied. Existing installed release selection is not certified by this tree.

The reviewed follow-up was **A.9E-A attendance contract admission and release
reconciliation**, required before treating E as CLOSED or starting installed F.
E-A reused C-C's operation/transitive-schema equivalence audit and write-once
builders to issue new versioned admission/manifest/release/registry and paired
activation/rollback. It preserved all old bytes and the same admitted Skill
operation set, and reconciled active configuration and historical-builder tests.
Do not mutate old hashes in place, exclude failing tests, disable OpenAPI strict
verification, or substitute a component PASS for release admission. Installed
signed trust, least-privilege roles, Compose/OCI and parent Full Gate remain F/A.9.

No Checkpoint or Repository Full Gate was executed for E/E-A, and no DGX call or
OCI rebuild was made. Changes remain uncommitted; the admission decision is now
implemented and verified as recorded in E-A.
The source Web development server at `http://127.0.0.1:5199/` is not an installed
acceptance environment; its AE proxy requires the separately configured backend.
