# W80-CA00Z-A.9H Historical Organization/Workforce Authority Reconciliation

- Date: `2026-12-27`.
- Status: `H1_H2_CLOSED_H3_NOT_STARTED`; reconciled `2026-12-28`.
- Source audit: `6970e6bb143823c7128962cf14c4ded5caf5da54`.
- Parent: `W80-CA00Z-A.9`; predecessor: `.9G`.
- Installed attendance acceptance: `NOT_GRANTED`; Stage-B entry: `BLOCK`.
- This document authorizes no runtime activation, historical data admission,
  schema migration, immutable-lock replacement, or live execution by itself.

## 1. Purpose And Entry Evidence

Reconcile legitimate historical workforce onboarding with the existing
append-only organization foundation. Do not remove the protection that exposed
the installed test's invalid temporal assumption.

[A.9G](NeX_MyBee_W80_CA00Z_A_9G_Governed_HR_Setup_Catalog_and_Day_Reconciliation_Product_Entry_v1.0.md)
adds the governed public setup/catalog/day commands. Its installed R4 run
records twelve successful preparation calls, then receives
`404 HISTORICAL_ORGANIZATION_NOT_EFFECTIVE` for day reconciliation. The runner
creates a new organization now but selects the previous calendar month. An
earlier `effective_from` on the current row does not prove that month's
organization structure or employee roster.

The [G execution record](../../slices/mybee_phase1_w80_ca00za9g_governed_hr_product_entry.md)
preserves that refusal and zero-residue result. The final canonical G-R3
Repository Full Gate at `55d8a970` independently passes: 27916 tests passed,
255 opt-in skips, statement `96.020310%`, branch `94.244434%`, and shell exit
`0`. Strict HR/actual PostgreSQL passes 678 cases at `99.72%` / `98.92%`.
These quality results are not installed attendance business acceptance.

`.9H` establishes an evidence and time contract first. Without authoritative
past facts, the correct outcome remains refusal or a separately declared
prospective journey, not a fabricated successful historical close.

## 2. Source-Backed Findings

| Existing source | Verified behavior | Reconciliation consequence |
|---|---|---|
| [Organization writers](../../../services/nex-eos/nex_eos/organization.py) | CREATE/ASSIGNED history uses the current row's `created_at`; revisions append new facts with their change instant | Current `effective_from` is not a historical import command |
| [Typed organization history](../../../services/nex-eos/nex_eos/organization_history.py) | Only `LIVE`/`BACKFILL` origins; source-version uniqueness; deterministic event hashes; observation reduces events by `effective_at` | Do not add an unreviewed origin or insert a pretend LIVE version for older facts |
| [History migration 2579](../../../database/nex-eos/migrations/2579_eos_organization_history.sql) | Typed history constraints and DB-level UPDATE/DELETE rejection | Preserve existing rows, keys, hashes and protections |
| [Writer guard 2580](../../../database/nex-eos/migrations/2580_eos_organization_history_writer_guard.sql) | Current projection writes require matching history in the same transaction | Historical onboarding must not bypass or impersonate a projection write |
| [Y-A.4 backfill](../../slices/mybee_phase1_w80_ca00ya4_backfill_and_completeness.md) | A current snapshot starts at `updated_at`, marked `BACKFILL / PARTIAL_PRE_FOUNDATION` | Re-running backfill cannot recover or certify earlier facts |
| [Historical authorization](../../../services/nex-eos/nex_eos/organization_historical_authorization.py) | Fresh OA plus current EOS leadership gates the requested historical observation | Former leadership must never revive current read or command rights |
| [Workforce authority](../../../services/nex-eos/nex_eos/hr_workforce_authority.py) | Current actor/company authority, owner timezone, PRIMARY membership intervals, bounded pagination and source-hash binding | Preserve SELF/TEAM/COMPANY checks and current authorization independently of past facts |
| [HR authority contracts](../../../services/_shared/nex_runtime/hr_authority_contracts.py) | Frozen, extra-forbidden typed receipts with `history_complete` and `period_complete` | No undeclared receipt fields or consumer-validation relaxation |
| [Installed G runner](../../../scripts/deployment/run_mybee_w80_ca00za9g_installed_product_entry.py) | New public provisioning followed by a previous-month selector | Audit test data origin and temporal eligibility before rerunning |

The interval resolver can return segments when the root exists during only
part of an interval. The workforce service currently aggregates completeness
labels from returned facts and checks elapsed period separately. Those labels
alone must not be treated as a certificate that every requested segment or
every eligible employee is proven. `.9H` must test coverage and explicit gaps,
not only remove the initial root-not-effective response.

## 3. Fixed Time And Immutability Boundary

| Time | Meaning |
|---|---|
| Authorization time | Server now: current OA identity, scopes, revocation and current EOS company/leadership |
| Business-valid interval | When an organization, membership or leadership fact actually held; half-open `[from, to)` |
| Existing history `effective_at` | The existing event's resolution boundary; preserve Y-A reduction semantics |
| Recorded/admitted time | When the system actually stored or admitted evidence; server-assigned now, never backdated |
| Observation selector | Requested historical instant or period; never an instruction to grant historical authority |

Keep the implemented [Y-A foundation](NeX_MyBee_W80_CA00Y_A_Append_Only_Organization_Membership_and_Leadership_History_Foundation_v1.0.md)
and [Y-B READ boundary](NeX_MyBee_W80_CA00Y_B_Organization_Scoped_Project_Proposal_Voucher_and_PnL_NSL_Activation_v1.0.md)
compatible. Do not globally change `effective_at` to `valid_from`, reinterpret
`observation_time` as a new knowledge-time cutoff, or claim existing full
bitemporal query support. Any new admission-time semantics must be explicit
and versioned before consumption.

Preserve append-only facts, including rejected/conflicting admission attempts
where an audited command is recorded. Corrections or withdrawal of admitted
evidence use a new immutable decision linked to its predecessor. They do not
edit an old history row, reuse its source version, relabel its completeness,
or delete its provenance. A hash proves content identity, not source authority.

## 4. Prospective And Historical Product Modes

### 4.1 Prospective Foundation Is The Default

Use only the period supported by actual LIVE foundation and subsequent events.
Do not extrapolate a new organization's current parent, members, status or
leadership into a previous month. `COMPLETE` on a LIVE row means completeness
of that recorded fact, not completeness before its first proven instant.

A prospective journey may verify an eligible elapsed day and an open/partial
period. It cannot claim an earlier full-month close or parent acceptance that
it did not execute. If a complete eligible month is not available, report that
limit explicitly. Do not change the installed clock or silently narrow the
user's requested period to manufacture PASS.

### 4.2 Governed Historical Admission Is Explicit

Support an existing organization's migration only when a permitted operator
can provide authoritative historical records and stable identity mappings.
A legal company can predate system/Tenant provisioning, but a new system ID
does not itself prove that continuity. Neither an old date entered in a form
nor a copy of today's directory is sufficient.

Before admission, EOS must validate a bounded immutable candidate containing:

- Tenant/company and stable organization/employee identity references, including
  explicit legacy-to-current mappings where needed. No name-only matching.
- Typed organization, ancestry, membership and, when relevant, leadership facts
  for the claimed intervals, with source reference/version and evidence digest.
- Source authority basis, covered population and intervals, known gaps, and
  whether a record represents an explicit absence/end or unknown information.
- Candidate revision/content hash, command replay identity and predecessor
  reference for a correction. Reuse `nex_runtime` semantic hashing helpers.
- Server-derived submitter, current authorization revision and review/admission
  decision. Caller-supplied `approved`, `COMPLETE` or receipt hashes are not
  authority. Preserve the evidence basis and admitting actor for audit.

Freeze the exact permitted source classes, current OA action/grants and
review policy in `.9H.1` before implementing a positive admission. Ordinary HR
setup rights or Platform/Tenant administrator labels do not implicitly grant
historical certification rights. If a review policy requires BUSINESS_FORMAL
or separation of duties, reuse its real existing workflow; never invent an
approval proof or add a parallel approval engine.

The candidate covers only evidenced facts. Current employee profiles may map
an identity for display; they do not prove historical employment or company
membership. No payroll, medical or unrelated personal data is required. Use
existing protected evidence storage if source documents are needed; ordinary
logs contain references, counts and digests, not raw personnel documents.

No source bundle is admitted by this design document. For development, synthetic
historical input is allowed in an isolated test Tenant, provided public AE
commands and actual independent WC/EOS review create the authority. Such a test
does not certify a real company's historical employment. The fixture must not
provide an approved receipt, mutate LIVE history, change the installed clock or
replace review. Without actual approval, retain `UNPROVEN`/blocked operation.

## 5. Ownership And Storage-Fit Gate

| Component | Responsibility |
|---|---|
| OA | Current identities, explicit human/service grants, session revocation and fresh authorization; not a second organization-history SoR |
| EOS | Company/organization/employee mappings, historical evidence validation/admission, deterministic graph/roster resolution and receipts |
| HR | Consume verified EOS workforce intervals; resolve work schedules/access/leave and calculate day/month capacity; no duplicate organization history |
| AE/Web | Authenticated public administration/review facade, owner-safe gap/rejection messages and receipts; not an authority source |
| WC | Existing human review only if required by the admitted policy; no workforce authority inference from routing or claim |

Reuse existing APIs, repositories, hashing, bounded queries and current
processes wherever their semantics fit. No new owner-service, worker, queue,
NSL Skill, model-provider call or deployment image is planned.

The current history schema is not a generic import log. Its unique
`(tenant_id, source_entity_id, source_version)` contracts, typed event/origin
checks, foreign keys and writer guards must be audited together. Do not reserve
fake current versions or change a projection solely to make an import fit.

The reconciled `.9H.1` decision reuses immutable electronic-document revisions,
DOCUMENT_SIGNOFF scoped cases and persisted WC/EOS decisions. A typed governed
catalog extension holds the input; deterministic admission is derived only from
the final approved revision/content/definition/case/policy/decision chain.
No new table or migration is needed. LIVE source versions and current projection
writers remain independent and unchanged. A correction is a new independently
reviewed document linked to its approved predecessor, not a rewritten history.
Resolver conflict/coverage precedence belongs to `.9H.3`, not an implicit latest
approval rule. Do not edit immutable locks, old migrations or disable triggers.

The review policy is current ACTIVE BUSINESS_FORMAL document signoff with at
least one APPROVAL and REQUESTER_EXCLUDED on every blocking stage. Explicit
custodian manage/submit/read and reviewer admit/read actions do not follow from
ordinary admin roles. All reviewers need current same-company identity and
history-admit authority; APPROVAL also needs current matching EOS leadership.
The public entry is `/api/v1/organization/history-admissions`, reusing existing
document preview/submit and WC human decisions. The strict workforce v1 receipt
is not replaced by the separate historical-source admission read model.

## 6. Resolution, Receipts And Recovery

1. Evaluate current OA and EOS actor/company scope first. TEAM access still
   requires current admitted leadership; historic leadership alone grants
   nothing. Service authentication and human authorization remain separate.
2. Resolve proven company/root ancestry and workforce intervals in a bounded
   consistent EOS snapshot. Require stable identity/company linkage and the
   relevant interval intersections, not merely a root with the same name.
3. For a requested complete-period result, establish coverage of the required
   organization graph and eligible roster population. Known non-employment is
   distinct from an unknown gap; do not demand employment for an entire month
   from an employee who verifiably joined or left partway through it.
4. Join LIVE and admitted historical facts only under an explicit deterministic
   precedence/conflict contract frozen in `.9H.1`. Identical facts may converge;
   conflicting intervals, cycles, ambiguous mappings or unproven split/merge
   succession fail closed. Neither LIVE nor imported data silently overwrites
   an independently conflicting fact.
5. Bind the result to selector, tenant/company/actor, source/admission revisions,
   proven coverage, graph/roster digests, timezone, current authority and expiry.
   Keep existing source-bound pagination: a changed source requires restart,
   not mixing pages from different admissions.
6. Preserve existing strict v1 receipt validation and meanings. If additional
   provenance/coverage cannot fit, introduce an explicitly admitted version or
   referenced typed evidence with compatible consumers and exact negative
   tests. Do not add fields to an extra-forbidden payload or turn completeness
   flags into a bearer grant. Receipt expiry is not extended by this amendment.
7. `history_complete` and `period_complete` are independent. Future or partial
   periods, missing coverage and authority outages cannot become closeable
   simply because an admission exists. Work-calendar, schedule, source, leave
   and entitlement validity remain separately required by their owners.
8. Recheck current authority before command/replay admission. Once authorized,
   exact command replay returns the same immutable decision without duplicate
   facts; changed content conflicts. Crash/restart and concurrent requests
   cannot partially publish an admission and its resolved evidence.
9. Later imported/corrected history invalidates affected live resolution/cache
   identities through versioned source hashes. It does not rewrite an already
   stored day result or closed month. Use existing authorized recalculation,
   correction/reopen and new snapshot revisions, preserving earlier evidence.

Recovery of an already persisted terminal approval/effect remains governed by
[A.9A](NeX_MyBee_W80_CA00Z_A_9A_Installed_Authority_and_Effect_Delivery_Contract_Reconciliation_v1.0.md):
exact trusted delivery recovery does not require recreating the former human
approver's role. This exception is not new permission to admit history, issue a
fresh attendance command or query after revocation.

Rollback disables any newly admitted historical-consumption path and returns
unsupported historical requests to a typed refusal. It never deletes evidence,
restores historical OA grants, rewrites current projections, or weakens the
existing prospective/Y-B paths. Frozen prior-source receipts remain audit
facts, not reusable current authority.

## 7. Execution Order

Proceed one sub-Slice at a time. Names below are planned boundaries, not claims
that public historical-admission endpoints or migrations already exist.

| Slice | Scope and exit condition |
|---|---|
| `.9H.1` Source, Temporal Contract And Storage-Fit Closure | Inventory G's selector and real source availability; freeze prospective/historical cases, identity continuity, coverage/conflict semantics, OA grants/review, API/receipt compatibility and persistence decision. Stop rather than infer absent historical authority |
| `.9H.2` Governed Historical Evidence Admission | Only after `.1` authorizes this path: minimal EOS handler plus authenticated public AE entry, source validation, immutable revision/admission/replay, current authority and reviewed additive migration if required. No raw DB seeding |
| `.9H.3` Workforce Resolution And Receipt Reconciliation | Bind admitted intervals and coverage to existing EOS/HR authority consumption; preserve current OA/leadership, strict validation, existing history writers and Y-A/Y-B semantics |
| `.9H.4` Protected Gate And Installed Re-entry Decision | Actual PostgreSQL, signed installed/public commands, negative/replay/restart/rollback, numbered browser evidence and zero residue; explicit decision to resume G and parent A.9 |

If `.1` finds only prospective data, record that outcome. `.2` is not implicitly
complete or replaced by a fixture. A scoped prospective test may proceed where
valid, but the full prior-period acceptance remains deferred until its real
prerequisites exist.

After `.9H.4`, resume `.9G` day/month/restart acceptance, then the parent's full
approval-to-attendance, leave/conservation, close/reopen, recovery/DR and privacy
journey. `.9H` alone does not close `.9G`, A.9, or grant Z-B/Z-C activation.

## 8. Required Acceptance Matrix

| Case | Required result |
|---|---|
| New organization, previous month, no historical evidence | Existing typed historical refusal retained; no mutation |
| Eligible prospective interval | Only proven elapsed facts returned; partial/open month not relabeled closed |
| Governed evidence of a pre-system company/roster | Public admission and identity continuity verified; only the bounded proven interval becomes eligible |
| Missing source authority, ancestry, population coverage or employee mapping | Incomplete/denied result, not current-projection fallback |
| Partial-month join/leave, move or leadership change | Exact interval intersection; explicit gaps; no missing-cost or capacity invention |
| Conflicting overlap, altered digest, ambiguous mapping or split/merge | Typed conflict/unproven lineage; no overwrite or name-based inference |
| Old leader, inactive/revoked user, cross-company/Tenant | Current authority denial, including replay; no historical-rights revival |
| OA unavailable or expired/mismatched receipt | Fail closed, no command mutation and no extended TTL |
| Replay, concurrent admission, crash/restart and ACK loss | One logical admission; stable decision/evidence; changed semantics rejected |
| New historical correction after closed attendance | Earlier snapshots unchanged; only authorized new recalculation/reopen revisions |
| Existing history immutability and projection writers | PostgreSQL UPDATE/DELETE denial and same-transaction guards retained; Y-A/Y-B and Project-history regressions pass |
| Strict receipts and bounded pagination | Old supported contracts preserved; unadmitted versions rejected; changed source cannot mix pages |
| Installed operation and rollback | Signed Compose/public AE path, actual day/month eligibility, restart/rollback refusal and no fixture authority |
| Evidence and cleanup | DOM assertions before `001_` onward screenshots, content-safe logs, SELECT-only DB evidence, zero generated residue |

Product mutations must use Web/public authenticated AE commands converging on
EOS/HR owner handlers. Test fixtures may author input files and expected values,
not certify facts, inject receipts or mutate owner business tables. Read-only
database evidence is permitted. No clock override, trigger bypass, static
workforce authority or test-only owner wiring is installed acceptance.

Do not hardcode Tenant, company, organization count, employee/leader, month or
source-specific business values in product code. Test multiple histories,
period boundaries and identities. Current directory labels must not be
presented as proven historical names.

Preserve HR coverage floors `98%` statement / `96%` branch and repository
`96%` / `94%`; no exclusions, ownership changes or threshold reductions to pass.
Run owner/focused regression and actual protected PostgreSQL as appropriate.
Use the canonical two-worker `ca00i7` Full Gate with its frozen 300-second
post-owner warm-up for final executable-change closure; cross-service protected
acceptance remains serial. Do not substitute skipped tests or merge unrelated
coverage to claim PASS. Documentation-only work does not rerun Full Gate.

No DGX call is required for this deterministic authority boundary. Real
installed evidence must record source/contract/image identities, actual test
DB/migration/index inventory, operation receipts, rejected scenarios and
cleanup; never hardcode a migration head or reuse old screenshots as new proof.

## 9. Current Handoff

Latest H.4 installed R12 and complete fresh Full R5 at `b7ff5c45` PASS; H.4 is
`CLOSED_INSTALLED_AND_FULL_GATE`. See [H.4E final evidence](../../slices/mybee_phase1_w80_ca00za9h4e_closed_audit_snapshot.md).
Nine test DBs/264 existing migrations, actual independent source review, public
day/month/restart, three ACKs, retired-source calculation denial with preserved
stored audit, fifteen screenshots and zero residue pass. Full shell exit 0:
28,211 passed/288 opt-in skips; aggregate 96.03%/94.23%, HR 99.65%/98.57%,
shared 98.45%/97.53%. Runtime's standalone coverage failure remains historical;
the required fresh Full Gate fallback passes without threshold changes.
The chronological records below retain their original scope/failures. G re-entry
is ready for separate reconciliation, not parent A.9 or Stage-B approval.

- [H.1 reconciliation](../../slices/mybee_phase1_w80_ca00za9h1_historical_authority_entry.md)
  closes review policy, explicit grants, temporal semantics and storage reuse.
  Synthetic development input is allowed; fixture authority is not.
- [H.2 implementation/evidence](../../slices/mybee_phase1_w80_ca00za9h2_governed_history_admission.md)
  records the governed public API, actual component approval and verification
  limits. Component/owner gates pass. Actual OA/WC/EOS PostgreSQL approval,
  rejection, revision/resubmission and multistage approval pass all four cases;
  12 generated schemas are removed and public snapshots remain unchanged.
  H.2 is `CLOSED_COMPONENT_AND_POSTGRES` and committed at `ae1da63` with H.1;
  no push was performed.
- [H.3 workforce/receipt reconciliation](../../slices/mybee_phase1_w80_ca00za9h3_workforce_receipt_reconciliation.md)
  is `CLOSED_COMPONENT_AND_POSTGRES`: EOS 3,765 tests, HR 678 tests and two
  actual three-owner PostgreSQL cases pass; six generated schemas are removed
  and public snapshots remain unchanged. Explicit v2 source coverage and
  provenance preserve strict v1 contracts and existing LIVE history. Current
  OA/company/leadership remains the access boundary; historical leadership
  cannot revive a grant.
- [H.4 installed re-entry](../../slices/mybee_phase1_w80_ca00za9h4_installed_reentry.md)
  is `CLOSED_INSTALLED_AND_FULL_GATE`. The user approved
  [H.4A](../../slices/mybee_phase1_w80_ca00za9h4a_requester_authority.md) for
  a minimal generic correction and real-resolver regression, not fixture
  authority. Its 144 focused regressions and installed R5 preview/submit pass;
  a real WC PENDING item exists. R5 exposes a separate electronic document
  review-display gap. The user approved
  [H.4B](../../slices/mybee_phase1_w80_ca00za9h4b_review_projection.md), now
  in progress with 209 final focused passes and one existing PostgreSQL opt-in
  skip. The EOS owner lane passes 3,933 tests with 91 opt-in skips, but complete
  coverage/installed acceptance is still pending.
  Installed R7 at `7f102ea7` passes independent browser review/approval, actual
  WC worker delivery and EOS historical admission. Work-schedule setup then
  refuses a newly onboarded current employee because it requires whole-day
  history completeness. The user approved
  [H.4C](../../slices/mybee_phase1_w80_ca00za9h4c_current_setup_authority.md)
  to separate fresh current-point setup authority from strict attendance period completeness, without a fixture
  bypass. Nine R7 schemas and Docker resources are removed; public inventory is
  unchanged. The pre-H.4C source Full Gate was interrupted (exit 130); no partial
  coverage is reused. Fresh installed re-entry and Full Gate remain required.
  Installed/parent PASS remains ungranted, and no push is performed.
  H.4C subsequently verifies current setup in installed R8/R9, with complete
  cleanup but preserved browser transport failures. Frozen Full Gate R4 passes
  Python/coverage and fails one Web timeout; unchanged React replay passes but
  is not Full Gate closure. The user approved
  [H.4D](../../slices/mybee_phase1_w80_ca00za9h4d_nonfinancial_decision_admission.md)
  for the independently confirmed non-financial WC-to-AE receipt boundary.
  Final 54/113 focused cases and AE Slice (8,355 passed/60 opt-in skips;
  96.28%/94.05%) pass. No fake financial envelope, new table/queue, migration or
  lock change is introduced. Clean-source installed re-entry is pending.
  Latest R11 at `e2f1eebf` verifies three actual WC delivery ACKs, day replay,
  month close, restart and independent rejection/correction. Overall FAIL is
  preserved: source retirement also blocks stored CLOSED-period audit reads;
  EOS pooled snapshot admission separately shows DBAPI `INTRANS` errors.
  Thirteen screenshots and complete nine-schema/Docker zero-residue evidence
  are retained. Proposed H.4E requires separate scope approval before further
  product changes, installed re-entry and the final Full Gate. No parent grant.
  The user subsequently approved
  [H.4E](../../slices/mybee_phase1_w80_ca00za9h4e_closed_audit_snapshot.md).
  Its focused/current-authority and nine-owner PostgreSQL guards pass, as does
  HR Slice at 99.58%/98.34%. Standalone shared runtime coverage is FAIL despite
  all 2,229 cases passing; retain the unchanged floors and require the existing
  fresh Full Gate fallback, not partial-coverage reuse. Clean-source installed
  acceptance and Full/parent closure remain pending. No push.
- Prior G quality/packaging evidence remains separately valid for its recorded
  source; it is not an exact-head gate for future implementation.
- Parent installed attendance: `NOT_GRANTED`; Stage-B entry: `BLOCK`.
- H.3/H.4 commit is authorized for validated source. No push is authorized.
  H.3 itself claims no new migration, Compose/OCI execution, Full Gate or
  installed acceptance; H.4 records those separate outcomes.
