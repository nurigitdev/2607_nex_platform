# W80-CA00Z-A.9B Authority And Employee/Roster Owner APIs

## Status

- Date: `2026-12-24`
- Status: `CLOSED_OWNER_API_FOUNDATION`
- Evidence: owner API/component and actual EOS PostgreSQL, not installed E2E
- Parent `W80-CA00Z-A.9`: open; `W80-CA00Z-B` entry remains `BLOCK`
- No new process, queue, table, migration, signing system or permission SoR

The contract baseline is
[A.9A](../transition/MyBee_Phase1/NeX_MyBee_W80_CA00Z_A_9A_Installed_Authority_and_Effect_Delivery_Contract_Reconciliation_v1.0.md).
This Slice implements restricted workforce/roster resolution, not HR effect
activation or an installed close command.

## Product Contract

| Operation | EOS Route | State |
|---|---|---|
| `ORGANIZATION.WORKFORCE.RESOLVE` | `POST /internal/v1/hr/workforce:resolve` | implemented, runtime/OpenAPI registered |
| `ORGANIZATION.ATTENDANCE_ROSTER.RESOLVE` | `POST /internal/v1/hr/attendance-roster:resolve` | implemented, runtime/OpenAPI registered |
| `GENERAL.ELECTRONIC_APPROVAL_EFFECT.GET` | immutable effect reference read | deferred with producer/admission to `.9C` |

The last row refines the original A.9A Section 9 grouping: an immutable effect
must first exist with its terminal document, decision, policy and child-outbox
lineage. Its read API and HR consumer belong with that `.9C` producer contract,
not a fabricated or permanently successful placeholder in `.9B`. A.9A remains
the dated source-contract baseline; its original proposed-API status is not a
current statement that the two workforce APIs are absent.

The two owner routes admit only `nex-hr`, audience `nex-eos`, with both
`service:call` and `organization:attendance:resolve`. Existing service-token
admission is reused. Headers carry the admitted upstream actor/tenant; bodies
cannot supply actor identity, scope grants, authorization receipts or arbitrary
rosters. Hashes are content binding, never bearer grants or signatures.

EOS independently calls the existing OA effective-authorization source on each
request. Active subject, exact tenant/subject, admitted action and OA revision
are required. Inactive/denied is `403`, network/unavailable or malformed owner
authority is `503`; no static-authority fallback exists in these APIs.

| Scope | User Action | Additional Owner Boundary |
|---|---|---|
| SELF | `hr:attendance:self:read` | active employee; selected subject must be actor |
| TEAM | `hr:attendance:team:read` | current leadership, company ancestry, historical team/company interval intersection |
| COMPANY | `hr:attendance:review`, `hr:attendance-period:preview/close/reopen`, `hr:attendance-capacity:read` | active actor and exact current legal-company membership |

Current primary membership must resolve exactly one active legal company.
Company IDs are authoritative UUIDs, not user-entered company names. A current
Tenant/Platform administrator role does not implicitly grant HR actions. Company
HR access in this foundation is restricted to the actor's own proven company;
delegated multi-company HR authority is not inferred.

## Reuse And Data Origins

- Shared `nex_runtime.hr_authority_contracts`: frozen, extra-field-forbidden
  query/response models and the existing semantic-hash helper. Shared code owns
  wire validation, not OA policy or EOS persistence.
- EOS `get_profile`: tenant-bound subject to employee-number/profile mapping.
  `employee_ref` stays the OA subject; no `employee:<number>` synthesis.
- EOS `resolve_subject_company_context` and legal-entity repository: current
  company ancestry and business timezone.
- EOS append-only organization history and existing current-leadership
  authorization resolver: historical PRIMARY membership intervals and graph
  provenance. HR does not read EOS tables or import EOS/OA repositories.
- A single PostgreSQL `REPEATABLE READ`, server-enforced read-only transaction
  is shared by the existing repositories for each owner request.
- EOS dependency factory and route registration use existing database/OA
  dependencies. Missing composition returns `503`, not a component fixture.
- HR `HttpEosHrAuthorityClient` is composed from `NEX_EOS_BASE_URL` and existing
  `NEX_HR_TO_EOS_SERVICE_TOKEN`. Missing token yields no client, not a mock token.
  Canonical HR-to-EOS grant is narrowed from broad organization/contact reads
  to the restricted resolver action; actual installed token/OCI admission stays
  in `.9F`.

## Historical And Pagination Semantics

Dates are inclusive company-local calendar dates, converted to half-open UTC
intervals. Requests span at most 366 days, pages at most 100 employees; resolution
fails closed above 500 employees or 5,000 membership intervals. No truncation
may masquerade as a complete close roster.

An optional aware `observation_time` freezes the data horizon for ongoing-period
pagination; it never sets authorization time. HR fixes it once per collection.
Entirely future dates/observation are rejected; a current month may be read only
through its observed past portion and is explicitly `period_complete=false`.
It cannot authorize close. Historical leadership cannot restore current authority;
current suspension of a target does not erase that employee's historical facts.
Transfers and join/leave dates remain intervals, not full-month assumptions.

`query_hash` binds tenant, actor, action, company, period and selectors, excluding
pagination and the observation horizon. `source_hash` additionally binds the
actual normalized observation end, current scope lineage, employee/profile and
membership versions, graph evidence and completeness. Fresh OA revision and
checked/expiry times are separate. Renewed receipts for a completed period with
unchanged sources keep the same source hash. Ongoing-period pages must use the
same observation cutoff. A continuation requires its first page's source hash;
source changes are `409`.

The HR consumer verifies strict response shape, schema/tenant/actor/company/
action/date/query binding, timezone/interval bounds, a maximum 60-second fresh
authorization lifetime, page size/count/has-next consistency, duplicate subjects,
and source/OA revision agreement across all pages. Redirects are not followed;
upstream private error details are not exposed. Default authoritative use rejects
incomplete history/period and empty results. An explicit incomplete read does
not become a close/write grant. Missing employee mapping is rejected rather than
silently omitted. Email, phone, names, leave reasons and attendance payloads are
not included in these restricted projections.

## Verification

- Focused API/resolver/consumer/contracts: `87 passed`.
- Four new production modules: statement `100%`, branch `100%` in that focused
  run only. This is not an HR owner-wide coverage PASS.
- Existing HR/facade, organization history, OA authorization, canonical trust,
  compatibility and A.9/A.9A regression: `174 passed, 2 skipped`. Skips are the
  separately opt-in historical Y-A.2/Y-A.4 PostgreSQL runners, not claimed PASS.
- A.9A source-contract audit: seventeen bindings, zero issues.
- EOS runtime/new OpenAPI schema parity and canonical specification validation:
  PASS; owner compatibility lock digest updated.
- Actual PostgreSQL: `1 passed`; all 82 observed EOS migrations replayed, read-only
  repeatable snapshot, owner API/client interoperability, reconnect, revocation
  and generated-schema cleanup verified (`temporary_schema_residue=0`).
  The test derives expected migrations from repository inventory, not a fixed
  count. Public/dev business data unchanged.
- Full Gate, Compose/OCI, signed OA-to-HR installed E2E, DGX and Playwright are
  not run in this Slice. They are not replaced by local TestClient/MockTransport.
- Existing Starlette/httpx deprecation warning remains non-blocking.

Focused transport tests include actual EOS API responses produced by existing
owner writers/resolvers, consumed by the real HR client; they do not author
successful authority response fixtures for this interoperability check. Other
MockTransport cases are deliberately malformed-response unit tests. Test service
tokens/OA sources are component doubles, not signed installed-trust evidence.

The actual PostgreSQL gate admits only `nex_eos_test` / `nex_eos_user`, creates a
generated `w80_za9b_*` schema, runs the existing migration inventory twice,
exercises real repositories/API-to-client mapping, verifies read-only repeatable
snapshot, reconnect/replay, team/tenant isolation and revocation, then removes
its schema in `finally`. No public/dev business rows or role attributes change.

Reports: `reports/mybee/w80-ca00za9b/`:
`focused-junit.xml`, `focused-coverage.json`, `reused-regression-junit.xml`,
`postgres-junit.xml`, `a9a-contract-regression.json`.

## Next Boundary

Proceed to `.9C`: terminal child operation/outbox, immutable effect read,
explicit HR transport and atomic effect admission, then the planned Checkpoint.
Daily/monthly command replacement and AE/Web review remain `.9D/.9E`; installed
trust/readiness/OCI and owner-wide coverage closure remain `.9F`.

Existing hash-only day/monthly handlers are still compatibility components;
storing the new client on HR app state does not activate those commands or make
their caller-built receipts valid installed authority. Parent A.9 installed
acceptance, least-privilege runtime-role review and Stage-B admission stay open.
