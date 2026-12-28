# W80-CA00Z-A.9H.2 Governed Historical Evidence Admission

- Date: `2026-12-28`.
- Base source: `05c698f1b2d2b242ba79474450cf84c3b8ee4bc6`; uncommitted H.1/H.2 worktree.
- Status: `CLOSED_COMPONENT_AND_POSTGRES`.
- H.1 policy/storage decision: `CLOSED`; H.3/H.4: `NOT_STARTED`.
- Parent A.9 installed acceptance: `NOT_GRANTED`; Stage-B entry: `BLOCK`.

## Entry And Productization

The [H.1 reconciliation](mybee_phase1_w80_ca00za9h1_historical_authority_entry.md)
permits synthetic historical input in an isolated development Tenant. Only
public AE submission and actual independent WC/EOS review create admission.
Input dates, fixture content, administrator labels and supplied hashes do not.
Successful synthetic review proves product behavior, not real company history.

Installed business changes must use public AE APIs. Direct business SQL mutation,
forged receipts, installed clock override and trigger bypass remain forbidden.
Component setup uses owner repositories for foundation identities/policies; this
is explicitly not installed public provisioning evidence. Approval exercises use
real OA resolution, real WC human decisions and EOS finalization, not canned
approved authority. TestClient and development token transport do not establish
signed installed trust.

## Policy And Storage

- Custodian: explicit `ORGANIZATION_HISTORY_CUSTODIAN` profile with history
  manage/submit/read actions. Reviewer: explicit
  `ORGANIZATION_HISTORY_REVIEWER`, history admit/read and existing approval
  read/decide/consent actions. Ordinary/Tenant/attendance admins gain none of
  these implicitly. Fresh OA checks still run in EOS.
- Use a current ACTIVE BUSINESS_FORMAL document-signoff policy, at least one
  APPROVAL stage and REQUESTER_EXCLUDED on every blocking stage. Reviewers need
  current company identity and history-admit scope; APPROVAL needs the current
  EOS leadership role. Historical leadership cannot revive current permission.
- Store typed source input in an existing immutable `eos_ea_document_revision`.
  Reuse electronic-document revision locks, scoped approval cases, decisions and
  existing WC routing. No new table, migration, queue, process or service image.
- Governed catalog extension `ORGANIZATION.HISTORY_ADMISSION.PROPOSE`, handler
  `eos.organization-history-admission.v1`, is explicit opt-in. The frozen legacy
  46-document inventory, its digest and default seed are unchanged.
- Input: `CUSTODIAN_LEDGER` / `ORGANIZATION_CHANGE_RECORD`, bounded UTC half-open
  intervals, source references, custodian attestation, explicit population and
  stable organization/employee IDs. At most 100 entries per fact collection,
  100 population IDs, and 10,000 serialized input characters. Unknown identities,
  ambiguous overlaps, disconnected graphs, missing active ancestry and future
  periods fail closed. No automatic name matching or copying today's roster.
- An admission is a deterministic read model of final persisted approval, not a
  caller-provided token. Recompute immutable input/revision hashes; verify
  Tenant/company/requester/revision, definition, case, policy, complete ordered
  independent decisions and final receipt before issuing `admission_hash`.
- Correction: new source review with `supersedes_document_id` referencing an
  approved same-company predecessor. Old input/approval remains immutable. H.3
  must reject ambiguous/conflicting sources and define coverage selection; a
  later approval does not implicitly supersede all earlier facts.
- LIVE organization/membership/leadership rows, versions, DB triggers and atomic
  writers are untouched. No facts are inserted into those streams by admission.

## Public Path And Compatibility

| Public AE path | Purpose |
|---|---|
| `POST /api/v1/organization/history-admissions/definitions` | Publish typed governed definition bound to review policy |
| `POST /api/v1/organization/history-admissions/definitions/{id}:transition` | Existing reviewed/admitted-inactive/active lifecycle; exact retry |
| `POST /api/v1/organization/history-admissions` | Create source-review DRAFT; server-derived Tenant/actor |
| `PATCH /api/v1/organization/history-admissions/{id}` | Immutable next DRAFT revision; exact retry, changed replay refused |
| `GET /api/v1/organization/history-admissions/{id}` | Current authorized read; admission only after final APPROVED |

Reuse public electronic-document preview/submit and approval-gate decisions.
The signed AE caller invokes corresponding internal EOS handlers. The browser
cannot submit authority, approval flags, Tenant or actor overrides. The AE
facade checks owner response identity/action/company bindings. Responses use
`Cache-Control: no-store`; existing datetime-bearing electronic responses use
the established FastAPI JSON encoder.

The new input JSON Schema and both static OpenAPI contracts are checked against
the runtime models/routes. Preserve predecessor versioned locks and receipts;
add `platform.ca00za9h2.v1.lock.json` and a reviewed semantic-delta receipt, then
update only the active compatibility alias. Platform/NSL pins and strict hash
validation stay unchanged. This metadata is not a source authority receipt or
an installed activation grant.

The existing strict NSL READ admission also pins the entire EOS OpenAPI file.
Reuse its equivalence/admission/release builders for additive version v5, signed
release metadata v14, registry file v15, runtime/coordinator locks v15 and
allocation-coordinator locks v9. The eight READ operations, request/response
schemas, OA actions, source/semantic digests and signed package bytes are
unchanged; no new NSL capability is activated. Preserve all predecessor files
and require the original owner contract for historical rollback. Promote the
same new pair through Compose, Containerfile, both context inventories, current
installation checks and deployment audits. No hash-failure fallback is added.

## Verification

| Evidence | Result / Scope |
|---|---|
| Initial focused + existing document/catalog/effect/profile regression | 172 passed; component transport |
| Final focused new contract/API/temporal tests | 82 passed, 1 explicit PostgreSQL skip; `w80-ca00za9h2-focused.xml` |
| New-module focused coverage | 413/416 statements; 130/134 branches; public AE/owner API/input model each 100% |
| HR owner Slice Gate | 661 passed, 16 opt-in skips; statement 99.58%, branch 98.33%; explicit 98%/96% floors retained |
| Static contracts | PASS: 311 schemas, 325 examples, 262 negative examples, 11 OpenAPI specs |
| EOS owner Slice Gate, rerun | 3,732 passed, 93 opt-in skips; statement 96.73%, branch 94.10%; `w80-ca00za9h2-eos-r2.coverage.json` |
| OA owner Slice Gate | 1,460 passed, 19 opt-in skips; statement 96.69%, branch 94.52%; `w80-ca00za9h2-oa.coverage.json` |
| Exact-once test ownership inventory, final r2 | PASS: 2,119 files, zero resolved missing/duplicate assignments |
| Ownership regression | 48 passed; `w80-ca00za9h2-ownership-regression.xml` |
| Current product deployment audit | PASS, zero issues; `w80-ca00za9h2-product-runtime-audit.json` |
| READ equivalence/release builders | PASS; eight READ operations and signed package unchanged, 18 existing capabilities retained |
| Final affected regression, 23 files | 662 passed, 3 explicit opt-in skips; `w80-ca00za9h2-affected-regression-r3.xml` |
| New Python lint / edited-source lint delta | PASS / no new findings; pre-existing findings not suppressed |
| Actual OA/WC/EOS PostgreSQL integration | 4 passed, no skips; public AE commands, real owner persistence and WC/EOS approval; `w80-ca00za9h2-postgres-r2.xml` |
| PostgreSQL zero residue | 12/12 generated schemas removed; three owner public-schema snapshots unchanged; final read-only namespace check zero |
| Post-closure component/contract regression | 83 passed, no skips; `w80-ca00za9h2-postgres-closure-regression.xml` |

Focus includes real multistage approve/reject, no preapproval admission, draft
revision/exact retry, decision ACK replay, current grant/leadership revocation,
cross-Tenant/ordinary-user refusal, source/case/receipt tamper, bounded graph and
partial intervals, explicit correction predecessor and no LIVE history mutation.
No direct SQL business update is used to simulate authority or corrupt a row;
negative owner-state tests use isolated copies/negative dependency responses.

The first EOS owner run found a helper extraction mismatch: the existing
electronic signoff check derives Tenant from its case, while the test's malformed
document has no Tenant field. Preserve the case-derived hash semantics so it
returns the original typed conflict rather than an uncaught KeyError. That run
also overlapped an H.1 JSON key rename; the complete owner rerun above supersedes
the failed run. No coverage floor or existing negative expectation was relaxed.

Deployment reconciliation also exposed stale active-version assertions and a
duplicated staging fixture list. Update active references, keep historical
artifact assertions and derive staging input filenames from the shared context
inventory rather than retaining a version-enumeration fixture. Check exact staged
bytes, including the separate profile-policy config destination. The canonical
stager now includes the existing AE VoucherCandidate execution schema already
required by the shared context. Both real-file context/load checks and drift
refusal tests pass in the final affected regression. These are packaging unit
checks, not an actual OCI build or container startup claim.

The final inventory detected two stale source digests after the staging and
installed-continuity test input updates. Refresh only those reviewed digests in
`repository_test_ownership.v1.json`; retain execution class, owner, risk signals
and rationale. The final inventory receipt is
`reports/quality/parallel/w80-ca00za9h2-inventory-r2.json`. No protected test was
reclassified into a concurrent lane.

The optional serial PostgreSQL component test validates service-local database
identity and the full dynamic migration inventory in fresh isolated schemas,
then runs approval, rejection, revision/resubmission and multistage approval.
Every path verifies ordinary-user/cross-Tenant refusal, reconnect stability,
schema cleanup and unchanged public row counts/indexes/triggers/migration
inventory. It requires `NEX_MYBEE_W80_CA00ZA9H2_POSTGRES=1` plus
`NEX_OA_TEST_DATABASE_URL`, `NEX_WC_TEST_DATABASE_URL`, `NEX_EOS_TEST_DATABASE_URL`.
No credentials belong in this document or the repository. Reconnect is not a
signed container/process restart proof.

### Connection Recovery (2026-12-28)

The earlier conclusion that connection information was unavailable was too
broad. The current execution shell had no PostgreSQL environment variables,
but historical regression receipts identify `127.0.0.1:5432` and the service-local
test database/role pairs. Existing local foundation setup records supply the
development authentication configuration. No new credentials were requested,
printed, stored in a new file or committed.

Historical evidence includes
`reports/quality/mybee-w70-01b6b5b5-protected-gate.json` and the A.9 parent/G
PostgreSQL and installed-journey records. Fresh connections to OA/AG/AE/CX/MO/
WC/EOS/WA/HR verified `current_database()`, `current_user` and
`transaction_read_only=on` for every expected `nex_*_test` / `nex_*_user` pair.
Migration versions were read, not changed. This establishes current connection
readiness, not H.2 integration, migration admission or installed acceptance.
No DDL, business mutation, permission change or live journey ran in this initial
connection check. The subsequent authorized isolated-schema gate is recorded below.

## Actual PostgreSQL Closure

The first existing approval/replay/reconnect PostgreSQL test passed. The final
matrix expands that same gate without adding product handlers or migrations:

| Journey | Verified result |
|---|---|
| `approve` | Public DRAFT and submit; actual WC decision and EOS APPROVED admission; exact decision ACK replay |
| `reject` | Actual WC rejection and EOS REJECTED; admission remains absent |
| `revise` | Public immutable revision 2, exact retry, changed replay refused, latest revision alone submitted and approved; both revisions retained |
| `multistage` | TEAM_LEAD then CEO; first decision remains PENDING with no admission, final independent decision produces APPROVED admission |

All four paths use real SQL OA authorization, WC work-item/decision persistence
and EOS document/case/decision persistence. Source-review commands and human
decisions enter through public AE routes. Foundation identities and policies
use the previously declared component repository setup, not public installed
provisioning. TestClient/development token transport and the in-process event
bridge remain component infrastructure, not signed Compose/worker acceptance.
Fixtures supply source input only; no approved historical receipt or business
authority is inserted directly into a database.

The final gate applies every observed repository migration to each fresh schema,
requires zero skipped migrations and confirms `current_schema()` before exercising
the API. Observed inventories are OA 25 / `2561_oa_service_principal_hr`, WC 17 /
`1010_wc_service_log_retention_history`, EOS 83 / `2582_eos_hr_effect_delivery`.
These are source-bound observations, not future hard-coded test expectations.

Each generated schema is removed in cleanup, including failure paths; known
cleanup failures are collected so the other owner cleanups are still attempted.
For all three owners, public row counts, indexes, triggers and migration versions
match their pre-case snapshots. A separate read-only post-gate check finds no
`w80_za9h2_%` schema and matches the public snapshot hashes across all four cases.
Existing role privileges are recorded, not changed or certified as least privilege.

Evidence:

- `reports/quality/w80-ca00za9h2-postgres-r2.json`: source-fingerprinted PASS receipt,
  four case properties, migration inventories, 12 removed schemas, public
  snapshot hashes and final read-only checks; no credentials.
- `reports/quality/w80-ca00za9h2-postgres-r2.xml`: 4 passed, zero failures/skips.
- `reports/quality/w80-ca00za9h2-postgres-r2.log`: sanitized execution output;
  existing Starlette/httpx deprecation is non-blocking.
- `reports/quality/parallel/w80-ca00za9h2-postgres-inventory.json`: final exact-once
  ownership, 2,119 test files, zero missing/duplicate assignments; protected
  PostgreSQL remains outside parallel owner lanes.

`.9H.2` is closed at its component/PostgreSQL boundary. No H.3 workforce receipt,
HR historical activation, H.4 installed acceptance, parent A.9 closure or Stage-B
entry is implied. No new Full Gate, OCI build, live browser journey, commit or
push is part of this PostgreSQL execution.

## Remaining Boundaries

1. H.3: integrate admitted evidence, completeness/conflict/withdrawal handling and strict
   current-authority workforce receipts. Current HR historical calls still use
   the existing resolver and may correctly refuse pre-foundation periods.
2. H.4: signed installed public provisioning/review, restart/replay and immutable
   protection, numbered Playwright evidence and zero residue. No new screenshots,
   Compose/OCI, DGX, Repository Full Gate, commit or push is claimed here.

The G-R4 prior-month refusal and prior source-bound Full Gate evidence remain
unchanged. Parent A.9 and Stage B remain open regardless of component PASS.
