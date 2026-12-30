# W80-CA00Z-A.9I.6B Company-Local Entitlement Date and Current Employee Authority Reconciliation

- Status: `CLOSED_CURRENT_POINT_AUTHORITY_INSTALLED_PROVEN`.
- Parent: I.6 installed cancellation acceptance; A.9 `NOT_GRANTED`, Stage B `BLOCK`.
- Finding source: `f801483c52afa2576a33e7bbe7c595c62a4b3781`.
- User approved minimal I.6B reconciliation and continued installed/Full Gate
  validation; no push. No new API, migration, table, queue or grant is planned.
  Do not label the blocked I.6 journey or Full Gate PASS.

## Actual Installed Finding

I.6 r2 reuses the existing original leave definition successfully. Cancellation
definition publish/review/admission/activation and explicit human Role/Group
composition pass through actual public AE APIs and signed owner calls.
The first public `leave-entitlements:issue` request returns 404.

This is **not a missing route** or an incorrectly encoded colon. The registered
HR handler calls its existing authority source; EOS rejects the requested
historical interval. DEBUG proves the causal chain:

| Observation | Actual value |
|---|---|
| EOS request time | `2026-12-29T23:26:15Z` |
| Authoritative company timezone | `Asia/Seoul` |
| Company-local current day | `2026-12-30` |
| First requested workforce business date | `2026-12-29` |
| EOS rejection | `404 HISTORICAL_ORGANIZATION_NOT_EFFECTIVE` |
| Public AE result | `404 HR_OWNER_REQUEST_DENIED` |

`ManualHrEntitlementAuthoritySource.resolve()` starts with `now.date()` on the
UTC clock. It learns the timezone from that first workforce response and only
then attempts the local day. A newly provisioned organization has no authority
for the previous day, so the first call fails before correction is possible.
The existing timezone unit fixture returns a successful synthetic response for
both dates and therefore does not reproduce this installed refusal.

`reports/quality/w80-ca00za9i6-r2-authority-diagnostic.json` derives these facts
from private JSON evidence and binds the source log bytes. It does not copy
headers, credentials or entire private payloads into the public record. The
failed installed receipt, ten numbered screenshots and DEBUG manifest remain
unchanged. All nine public row/schema snapshots match; schema/container/network/
volume residue is zero.

## Required Product Boundary

1. Resolve current company context and business timezone **first**, using the
   existing signed EOS attendance-context API with the same current OA action.
   Do not use a browser timezone, fixed `Asia/Seoul`, a guessed previous date or
   an exception-driven fallback to fabricate missing historical authority.
2. Reuse the H.4C current-employee point pattern for current ISSUE/ADJUST
   eligibility. Validate exact Tenant/company/employee/action, current target
   membership, current OA revision, observation point and bounded freshness.
   Audit the existing `history_complete` guard: incomplete full-day history is
   not automatically a false current point. Never set `history_complete=True`
   or discard completeness checks globally to make the command pass.
3. Keep the two times distinct. If `effective_date` is historical, independently
   require complete observed employee/company history on that date, using the
   same current OA revision. An old membership cannot revive current command
   authority; current point authority cannot manufacture past employment.
4. Preserve issued receipt/event/schema identities, immutable ledger history,
   exact replay with fresh current authorization, original entitlement-period
   binding, close/conservation locks and cancellation compatibility. Bind any
   additional authority-basis metadata to the existing immutable receipt hash.
5. Prefer existing context/workforce APIs, stores and signed grants. No new
   table, queue, process or broad privilege. Public contracts/immutable locks
   remain unchanged unless source audit demonstrates a real contract delta;
   any such delta needs a separately reviewed additive admission.
6. Verify UTC/local-day boundaries in both offset directions, newly registered
   employees, incomplete historical windows, historical effective dates, stale/
   changed OA, inactive/cross-company/cross-Tenant targets, grant replay and zero
   mutation on denial. Use actual OA/EOS/HR PostgreSQL and current owner APIs;
   HTTP doubles remain focused component tests, not installed proof.
7. Maintain HR statement >=98% / branch >=96% without exclusions or supplemental
   coverage merging. Re-run relevant EOS regression, then commit clean source,
   rebuild canonical OCI, resume I.6 and execute its Repository Full Gate.

## Reuse And Handoff

Existing reusable code: `nex_hr.setup_authority.AuthenticatedHrSetupCommands`,
`HttpEosHrAuthorityClient.resolve_context/resolve_workforce`, EOS current
organization/employee resolution, append-only organization history, existing
manual entitlement source/ledger and I.6's real public provisioning runner.
Fixtures supply inputs only; do not backdate the installation clock, inject
approval/entitlement rows, mutate a DB to fill the gap or relax historical
authority. The r1 catalog-input conflict and r2 authority failure remain
separate. I.6 is blocked until this product boundary is reconciled.

## Implementation And Verification In Progress

The HR source now resolves the existing EOS company context before selecting
the workforce date. Current ISSUE/ADJUST eligibility requires a fresh matching
OA revision and a nonempty employee membership interval ending exactly at the
owner's observation/authorization point. Actual whole-day completeness remains
unchanged in the receipt; it is not promoted to `True`. A past effective date
still uses a separate `require_complete=True` workforce request with the same
current OA revision. EOS reuses its existing current-target company check for
ISSUE/ADJUST as well as setup commands, preventing old membership from granting
current entitlement eligibility.

The existing immutable receipt includes `current_context_authority` inside its
hash-bound workforce basis. No command/operation/event identity, entitlement
schema, ledger row, original period, replay semantics or prior receipt is
rewritten. No API/OpenAPI, migration, lock, grant, table, process or queue changes.
Existing different-company requests retain `403`; missing historical employee
authority retains the actual owner's `404` instead of fabricating a result.

- Focused source/ledger/history/runner regression: 169 PASS,
  `reports/quality/w80-ca00za9i6b-focused-r4.xml`. The changed entitlement module
  independently reaches 100% statement/branch, zero exclusions; this focused
  report is not merged into the owner or Repository Full Gate.
- Actual isolated OA/WC/EOS/HR PostgreSQL/public AE regression: 4 PASS,
  `reports/quality/w80-ca00za9i6b-postgres-r3.xml`. ISSUE/ADJUST, fresh replay,
  current OA revocation, unknown historical employment, company/Tenant refusal,
  immutable receipts and existing concurrency/conservation tests pass. All nine
  public data/schema snapshots remain unchanged and isolated schema residue is
  zero (`w80-ca00za9i6b-postgres-r3.db.json`). These component transports are not
  relabelled as installed signed/browser proof.
- Preserve PostgreSQL r1/r2 failures: r1 caught a duplicate test-helper argument
  and the need to preserve the existing company-scope `403`; r2 caught the new
  negative assertion expecting `409` where the actual owner correctly emits
  `404` for nonexistent past employment. No authority guard was relaxed.
- Full ownership inventory: 2,159 files, zero resolved missing/duplicate tests,
  `reports/quality/parallel/w80-ca00za9i6b-entry-inventory-r1.json`. Ruff and
  `git diff --check` pass.
- Canonical HR Slice Gate: 5/5 commands PASS, 901 tests PASS without skips,
  `reports/quality/w80-ca00za9i6b-nex-hr-r1.gate.json`; statement
  `99.48437973915681%` (3,280/3,297), branch `98.39034205231388%` (978/994).
  Existing 122 exclusions are unchanged; no new exclusion or supplemental
  coverage merge. Schema/contract validation and product-dependency audits pass.
  All nine public data/schema snapshots and schema residue remain unchanged.
  Installed I.6 and its Repository Full Gate remain pending, not PASS.

## Actual Installed Re-entry At 9cdb2a79

Both canonical 10-image and AE product-runtime builds pass from clean source.
Installed r3 passes public entitlement ISSUE and exact replay for all five leave
classes, followed by all five original-document submissions, independent WC
organizational approvals and actual HR application. This closes the specific
company-local date/current-point authority blocker; no historical completeness,
current OA or immutable receipt protection was bypassed.

Parent I.6 then stops at a separate runner input mismatch: its cancellation
approval policy specifies transaction type `HR.LEAVE.CANCEL`, while the reused
electronic document workflow requests purpose `DOCUMENT_SIGNOFF`. The scoped
policy check refuses the mismatched purpose; the uncaught scoped exception
becomes EOS 500 / AE 502. Preserve the original receipt and private typed stack.
Correct the runner input to the existing `DOCUMENT_SIGNOFF` contract, not the
product policy guard. Improve the runner's submit receipt to retain HTTP status
and public error code. Typed projection of invalid-policy exceptions remains a
separate product-hardening concern, not a reason to weaken approval policy.

Evidence: `reports/deployment/mybee-w80-ca00za9i6-installed-cancellation-r3.json`,
`reports/quality/w80-ca00za9i6-installed-r3.db.json`, and
`reports/mybee/w80-ca00za9i6-nex-hr-history-8a214adf94d3/` with 21 numbered
screenshots plus `normal-failure-receipt.json`. All nine public data/schema
snapshots match; isolated schema/container/network/volume residue is zero.
No installed cancellation PASS, Repository Full Gate PASS, parent A.9 or Stage B
is implied by this narrower I.6B closure. No push was performed.

## Subsequent Installed Proof

`reports/quality/w80-ca00za9i6b-installed-r3-current-point-proof.json` binds the
private r3 logs without copying redacted authority fields. Ten successful
ISSUE/exact-replay requests use company-local `2026-12-30` while UTC is still
`2026-12-29`; actual whole-day completeness flags remain false. Matching point
and OA revision are enforced by executed owner guards and unit negatives, not
reconstructed from redacted log fields. This narrower proof does not relabel
the failed r3 journey PASS.

Parent I.6 r5 subsequently passes at `6f3dd32b`, including actual cancellation,
restart and same-event recovery. Its Full Gate r1 fails 13 stale test/quality
deployment expectations from approved I.4. See the I.6/I.6C records; I.6B product
bytes are unchanged, and no incomplete aggregate Gate is called PASS.
