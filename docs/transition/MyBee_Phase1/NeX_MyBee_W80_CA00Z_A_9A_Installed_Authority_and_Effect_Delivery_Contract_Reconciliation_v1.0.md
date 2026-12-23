# W80-CA00Z-A.9A Installed Authority And Effect-Delivery Contract Reconciliation v1.0

## 1. Status And Scope

- Date: `2026-12-23`
- Status: `CONTRACT_RECONCILED_IMPLEMENTATION_REQUIRED`
- Parent: `W80-CA00Z-A.9`, still open
- Installed activation: **not admitted**
- `W80-CA00Z-B` entry: **BLOCK**
- Evidence class: source-backed contract, not installed E2E

This amendment fixes ownership, data origins, authority checks, transaction and
delivery boundaries before filling the A.9 product gaps. It does not activate
an HR document, change a live permission, migrate a database, or add a process,
queue, or table. The existing OA/EOS/WC approval/runtime topology is retained.
No remote generation, embedding or reranker provider is needed.

Read the parent attendance design, the A.9 partial acceptance record, this
amendment, and its machine-readable inventory before further implementation.

## 2. Source-Backed Findings

| Source | Existing Reuse Point | Required Delta |
|---|---|---|
| OA `authorization_service.py` | `OaAuthorizationService.effective_authorization` | HR user scopes and company/organization-bounded consumers; no second permission SoR |
| EOS `authorization.py` | `HttpOaAuthorizationSource`, typed inactive denial | reuse fresh no-store query; validate tenant, subject, revision and scope |
| EOS `employee_directory.py` | `get_profile`, `(tenant_id, subject_id)` identity, unique employee number | restricted workforce projection, not contact-bearing admin-list access |
| EOS `organization_history.py` | append-only point/interval observation | employee/company-bound workforce and complete period roster |
| EOS `organization_historical_authorization.py` | fresh OA plus current leadership and historical roster | reuse internals/patterns with HR actions; do not grant company access from team scope |
| WC `approval_event_delivery.py` | durable approval outbox, AE receipt binding, mark-delivered after ACK | preserve existing WC-to-AE relay; no WC-to-HR delivery worker |
| AE `approval_decision_event_api.py` | BUSINESS_FORMAL relay to EOS | relay only; AE must not author a terminal HR effect from Web input |
| EOS `document_signoff.py` | `_advance_case` finalizes an electronic document in the signoff transaction | electronic-document terminal effect hook, not the business-proposal-only observer |
| EOS `business_transactions.py` | `execute_in_session`, idempotency and outbox | deterministic child operation per immutable effect |
| EOS `outbox_publication.py`, `oa_outbox_transport.py` | skip-locked publisher and routed transport | explicit HR event route and typed ACK; never fall through to default AE transport |
| HR `approval_effects.py` | durable receipt, leave ledger and exceptions | authoritative source resolution, complete lineage, atomic conservation and schedule effect |
| HR `daily_attendance.py`, `monthly_attendance.py` | deterministic reconciliation/close stores | replace caller-built authority; separate fresh authorization from stable business semantics |

The audit inventory binds seventeen existing source files to AST symbols and
relevant SQLAlchemy table columns. A matching symbol proves a reuse point exists,
not that the missing product path is implemented.

Two misleading assumptions are explicitly rejected:

- `SignedWorkforceReceiptResolver` currently verifies fields/hash, not a
  signature. Its existing name is not evidence of authenticated issuance.
- `X-NEX-Federated-Operator-Context` in EOS organization administration is
  base64-encoded context, not a signed grant. Reuse service admission and actor
  propagation patterns, but independently query fresh OA authority. Do not
  accept forwarded scope strings as the HR authorization decision.

## 3. Ownership And Topology

```text
Web -> AE electronic-approval facade -> EOS DRAFT/revision/submit
                                      -> WC human approval/consent routing
WC approval outbox -> existing WC delivery worker -> AE relay
                    -> EOS signoff -> terminal document + effect child outbox
existing EOS outbox publisher -> explicit signed HR transport -> NeX-HR
NeX-HR -> authenticated EOS immutable effect/workforce APIs
NeX-HR -> fresh OA effective authorization for current user commands
```

OA owns identity, active authorization, revocation and role/group provisioning.
EOS owns employee-directory binding, organization history, document definition,
immutable submitted revision, approval case and terminal document/effect source.
WC owns human routing/claim/decision delivery, not HR business interpretation.
HR owns attendance/leave/schedule effects, conservation and capacity. AE owns
session binding, public facades and Web projection. AG observes redacted health,
delivery state and error codes, not private attendance content.

An HR terminal effect is emitted only after EOS has finalized all blocking
APPROVAL/CONSENT stages. Non-blocking REFERENCE delivery ACK is not a prerequisite.
No effect is emitted for pending, rejected, cancelled or expired cases.

Reuse owner APIs and shared runtime libraries, not imports of another deployed
service's repository/package into HR. Promoting a genuinely shared HTTP/service-
admission helper is allowed if source review proves duplication; copying OA
permission resolution or EOS business rules into HR is not.

## 4. Identity And Two-Time Authority

Canonical `employee_ref` is the verified OA `subject_id` also present in EOS
`eos_employee_profile.subject_id`, tenant-bound. Employee number and name are
display/resolution inputs, not independent HR foreign keys. Company identity is
the EOS legal-entity UUID; its Code is for display. EOS must prove that company
through the employee's organization lineage, not a user-entered company string.

Existing prefixed fixture identifiers are not rewritten or silently matched by
string stripping. Historical records require an explicit owner-verified mapping
or remain unproven. Production must not synthesize `employee:<number>`.

Two times are always separate:

1. **Authorization time:** current active OA user, required action, current
   company scope, and current leadership where applicable.
2. **Observation/effect time:** effective EOS organization membership and
   leadership history over the requested attendance date/period.

Historical leadership never revives current access. Conversely, an employee's
present suspension does not erase proven historical attendance or change a
previously authorized terminal approval. Company HR may observe such history
under current HR authority. SELF access still requires an active user session.

The Stage-A workforce basis is proven, effective organization membership, not a
new employment-contract or payroll SoR. Missing pre-foundation history must be
labelled incomplete and block authoritative close; a current directory row is
not proof of historical employment. Mid-period join/leave and organization
transfers require per-employee effective intervals, not every company workday
being assigned to every employee.

## 5. Authenticated Authority Resolution

Hash references bind content and lineage only. They are never bearer grants,
issuer signatures or substitutes for service admission. Use established signed
service tokens, audience/scopes, OA introspection/JWKS and managed TLS libraries;
do not introduce a new signing system.

For user commands, AE derives tenant/actor from the validated session. HR accepts
that actor assertion only from an admitted AE service call, rejects conflicting
body identities, and re-queries current OA. An authenticated upstream service
assertion remains a trust boundary; arbitrary Browser headers are not equivalent.
OA explicit denial/inactive maps to `403`; network failure maps to retryable
`503`; malformed or mismatched authority fails closed.

HR pulls workforce/roster/effect data from authenticated EOS responses. It does
not accept a complete authority receipt or roster supplied by the Browser.
Requests and responses bind tenant, actor, action, company, date/period, source
revisions, request identity and completeness. All roster pages must agree on
scope/source version; truncation or mixed-version pages fail close. A missing
employee is not an empty, successfully authorized company roster.

Proposed minimal EOS owner contracts, **not yet OpenAPI/runtime admitted**:

| Operation | Owner | Input | Output |
|---|---|---|---|
| `ORGANIZATION.WORKFORCE.RESOLVE` | EOS | admitted tenant/actor/action, company selector, employee selector, date | verified subject/profile/company, effective membership, source versions, completeness |
| `ORGANIZATION.ATTENDANCE_ROSTER.RESOLVE` | EOS | admitted tenant/actor/action, company/organization selector, period, cursor | bounded employee intervals, organization history/source digest, pagination/completeness |
| `GENERAL.ELECTRONIC_APPROVAL_EFFECT.GET` | EOS | tenant and immutable effect reference | approved document revision, case/decision lineage, policy-bound typed effect and digest |

Reuse the existing employee repository and history resolvers inside EOS. Do not
read EOS tables from HR or expose full admin/contact projections. The existing
organization observation receipt has `write_allowed=false`; it is evidence to
compose with a separately authorized HR command, not a WRITE grant by itself.

Fresh OA checks, issuance/expiry and transport request IDs are separate from the
stable attendance/effect semantic hash. Renewing a receipt must not create a new
day revision, cause an exact close replay conflict, or replay a leave deduction.
Exact replay still performs current service/user admission as appropriate; it
does not grant suspended users result access.

## 6. Terminal Effect And Transaction Contract

EOS derives a versioned typed effect plan from the immutable submitted document
and admitted HR catalog definition. It binds content hash, definition digest,
line revision/hash, policy revision/hash, employee/company mapping and final
case/decision evidence. A post-approval mutable catalog cannot reinterpret it.

The four operation identities remain:

- `HR.LEAVE.REQUEST`
- `HR.ATTENDANCE.ADJUST`
- `HR.DIRECT_ATTENDANCE.REQUEST`
- `HR.FLEXIBLE_SCHEDULE.REQUEST`

Effects use deterministic identity from `(tenant, document_id, document_revision,
canonical_operation_id, effect_index)`. Event IDs are persisted once and replayed,
not regenerated on retry. Indexing per-date effects supports multi-day leave
without a new queue or hardcoded document/date dictionary.

At final approval, `EosDocumentSignoffService._advance_case` uses the existing
coordinator's `execute_in_session()` for a deterministic child business operation
per effect. Terminal document state, child operation/idempotency and its outbox
commit together. Failure rolls back all of them. Do not make the HR HTTP call
inside this EOS signoff transaction.

Do not append a second outbox to the original submission operation. Although
the table has event-type uniqueness, `_load_existing()` expects one outbox per
business operation. Child operations preserve that existing replay contract.
The electronic-document hook must not be skipped by the current
`terminal_observer` branch that returns when business-proposal context is absent.

Outbox payloads are minimal immutable references and typed effect digests, not
document body, leave reason, medical attachment or raw punch data. Add an explicit
HR route to `RoutingEosOutboxTransport`; all existing OA and AE routes retain
their behavior. Readiness must check the HR route, token, endpoint and dependencies
when HR effect activation is enabled.

HR resolves the immutable effect reference from EOS and verifies the complete
lineage before mutation. It must not accept arbitrary `effect` or
`approval_receipt` bodies merely because their hash matches. Terminal decision
authority is verified as the stored fact at decision time; do not require the
original human approver still to hold their role when delivering an old approved
effect. The producer/consumer service's current trust must still be valid.

This distinction also applies to WC-to-EOS ACK recovery. The existing signoff
calls `_authorize()` before `_load_replay()`. Implementation must preserve fresh
OA checks for every new decision while admitting an exact persisted-decision
replay under current service trust. Bind tenant/case/stage, WC event/outbox,
decider and decision hash to persisted evidence before returning that receipt.
A changed or unpersisted decision never uses this replay path. Add the explicit
case: commit approval, lose ACK, revoke human role, replay identical delivery,
recover ACK without a second effect or a new approval.

Within one HR transaction, acquire a tenant/company/employee/leave-class scoped
lock using the established PostgreSQL advisory-lock pattern, reload the ledger,
check conservation, deduplicate and append the receipt/effects. Schedule
assignment and receipt also share one transaction. Reuse/extend existing store
in-session APIs; no second ledger, inbox table or queue.

Ordinary approved leave must not create `CREDIT`/`ADJUST` entitlement. Entitlement
issuance requires separate HR-authorized policy evidence. Reservation and use
are policy-derived, effective-dated entries, not arbitrary user event kinds.
The implementation must freeze one effective-dated event plan and consistent
`as_of` balance semantics before activation; future leave cannot be double-used
or prematurely removed from both usable and reserved balances. Existing approved
facts are corrected only by authorized append-only compensation.

ACK contains `event_id`, `event_payload_hash`, `effect_id`,
`effect_semantic_hash`, and durable `effect_receipt_id`. EOS marks PUBLISHED only
after HR receipt/effect commit. ACK loss returns the same receipt on retry.
Concurrent same-effect delivery creates one effect; changed payload reuse is a
conflict without mutation. Poison events need observable blocked state and
bounded retry/backoff, not false PUBLISHED or an infinite hot loop. Storage-fit
review must cover the publisher's current PENDING/PUBLISHED-only behavior.

## 7. User Scope And UI Boundary

| User Capability | OA Scope | Additional Owner Check |
|---|---|---|
| Self attendance/leave | proposed `hr:attendance:self:read` | session subject mapped to the same verified employee |
| Team attendance projection | existing `hr:attendance:team:read` | current leadership plus bounded EOS roster |
| HR review/correction request | existing `hr:attendance:review` | explicit company/employee scope; approved correction before effect |
| Preview month | `hr:attendance-period:preview` | complete authorized company roster |
| Close month | `hr:attendance-period:close` | fresh OA, complete roster, unresolved gate, stable source version |
| Reopen month | `hr:attendance-period:reopen` | fresh OA, reason and latest period version |

No HR capability follows automatically from `workspace:use`, Tenant Admin,
Platform Admin, or an account's display role. OA role/group provisioning must
explicitly assign admitted scopes; existing administrative-role defaults are
not silently expanded. Service scopes and user scopes are checked separately.
HR calendar/schedule/source administration similarly needs both admitted
service action and current user authority.

`hr:attendance:team:read` must not admit the existing company-wide queue. Until
roster filtering is installed, the team view is unavailable, not broadened.
Web company and employee selectors use owner projections. Manager/HR review
must preserve correction approval and SoD. Close/reopen must become explicit
facade commands with preview/version confirmation; Browser-supplied authority
hashes are rejected. No raw attendance, leave reason or medical attachment
is added to ordinary logs or team/Stage-B projections.

## 8. Compatibility, Storage And Deployment

The v1 hash-only HR handlers remain component-test compatibility, not an
installed fallback. Installed test/staging/production must require the new
authority composition; missing dependencies fail readiness/commands closed.
Do not classify the installed `test` profile as permission to use fixture
authority. No silent fallback to `StaticWorkforceAuthorityResolver` is allowed.

Existing HR receipt/ledger/exception/schedule/day/close tables and EOS
business-operation/idempotency/outbox are reused. The existing HR receipt lacks
source document revision/hash, event/effect identity, definition and policy
lineage. Existing EOS outbox lacks a durable poison/blocked state. Consequently,
"no new table" is fixed, but "no migration" is **not** promised for implementation.
Additive existing-owner-table migrations are allowed only after storage-fit audit.
Preserve immutable old rows as legacy version; do not backfill invented authority
or disable triggers to rewrite them. No migration is executed in A.9A.

Reuse current signed service identities, endpoints, secret injection and Compose
processes. Required trust review includes HR-to-OA current authorization,
HR-to-EOS restricted workforce/effect reads, EOS-to-HR effect publication and
AE-to-HR per-operation commands. The existing WC-to-HR write grant is not the
canonical installed producer; remove its active use/grant in the compatibility
and deployment step without confusing old component tests with admission.

Do not grant HR broad EOS organization-admin or contact-read access. Add only
the restricted effect-read action that the new EOS endpoint actually verifies.
Existing calendar/schedule/source routes currently lack complete installed
writer grants; enabling their UI requires explicit action-by-action review.
OpenAPI, owner compatibility lock, Compose credentials, route readiness, OCI
contents and image-set admission must be promoted together in the relevant
implementation Slice. No extra worker/process is justified here.

## 9. Implementation Order And Gates

| Slice | Scope | Required Verification |
|---|---|---|
| `W80-CA00Z-A.9B` | restricted EOS workforce/roster/effect APIs; OA/employee mapping; HR authenticated consumers | self/team/company isolation, two times, inactive vs unavailable, partial history and paginated source stability |
| `W80-CA00Z-A.9C` | EOS terminal child outbox, explicit HR transport, atomic HR effect admission and effective-dated ledger | actual EOS/WC/OA/HR PostgreSQL; final approval/consent, rejection, concurrent delivery, ACK loss, rollback, restart and zero residue |
| `W80-CA00Z-A.9D` | effective schedule/day/correction and employee-interval monthly capacity | late/early/overnight, holidays, transfer/join/leave, closed/reopened version and conservation |
| `W80-CA00Z-A.9E` | roster-bound AE/Web review, preview, close and reopen | fresh authority, corrected employee mapping, explicit user confirmation, role-safe navigation and numbered Playwright evidence |
| `W80-CA00Z-A.9F` | installed trust/Compose/OCI and HR quality closure | unchanged thresholds, owner profiles, signed readiness, least-privilege runtime and package/route compatibility |
| `W80-CA00Z-A.9` resumed | full protected installed acceptance and Stage-B decision | public-facade approval-to-capacity E2E, process restart/replay, cross-Tenant, privacy, backup/restore, zero residue and Repository Full Gate |

Checkpoint after `.9C` before daily/UI expansion; final Full Gate remains
two-owner-lane as admitted. No threshold reduction, omitted HR coverage target,
fake installed receipt or direct business-table mutation is permitted to obtain
a PASS. Fixture use is limited to input authoring. Product writes in installed
journeys go through Web/public AE facades; DB access is evidence SELECT only.

## 10. Contract Closure Evidence

Machine-readable contract:
`deployment/audits/mybee-w80-ca00za9a-authority-effect-contract.v1.json`.

Source audit:
`scripts/quality/run_mybee_w80_ca00za9a_contract_audit.py`.

The audit verifies ownership/topology, identity and authority prohibitions,
transaction/replay/ACK policy, unchanged operation IDs, proposed API status,
source AST symbols/table columns and the resume order. Its receipt hashes the
contract and observed sources for traceability, not access authorization.

`PASS` means only `SOURCE_CONTRACT_ONLY`; it always reports
`runtime_activation=false`, `installed_acceptance_passed=false`, and
`stage_b_entry=BLOCK`. The A.9 product gap and coverage blockers remain active.
