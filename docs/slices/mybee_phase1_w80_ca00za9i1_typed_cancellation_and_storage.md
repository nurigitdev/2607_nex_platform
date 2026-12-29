# W80-CA00Z-A.9I.1 Typed Cancellation And Storage Foundation

- Date: `2026-12-29`.
- Status: `I1_FOUNDATION_CLOSED_RUNTIME_NOT_ACTIVATED`.
- Source entry: `78f7c0f7c8ef630c6bf96bac23ee2b6023f221e1`; changes are not yet
  committed or promoted to OCI.
- Parent A.9: `NOT_GRANTED`; Stage B: `BLOCK`.
- Cancellation execution/catalog activation: `NOT_ADMITTED`.

## Scope And Implementation

Implement [A.9I](../transition/MyBee_Phase1/NeX_MyBee_W80_CA00Z_A_9I_Governed_Leave_Cancellation_and_Balance_Restoration_Contract_v1.0.md)
contracts and storage only. Do not issue a cancellation authority, approve a
case, restore an employee's balance or enable an installed handler in this Slice.

The new [shared contract module](../../services/_shared/nex_runtime/hr_leave_cancellation_contracts.py)
provides frozen/extra-forbidden request, policy, owner preview, original target,
compensation, independent decision, authority and source DTOs. Integer minutes/
revisions are strict; target ordering is canonical; duplicates, over-cancellation,
foreign scope/document/class/period, unknown timezone, self decision, missing HR
consent, incorrect compensation identity/date and altered hashes are rejected.

Policy defaults deny retroactive correction and require independent HR consent,
explicit reopen and original-period restoration. Same-day requests use correction
policy. Preview expiry is bounded to 60 seconds; renewed timestamps are excluded
from the semantic preview hash, but the current authorization revision/company
binding is included. A preview remains a projection, not a permission grant.

All hashes use existing `nex_runtime.semantic_hashes`. New cancellation and
per-target event identities are domain-separated from unchanged v2 identities.
Full/partial multi-day, company-date/UTC boundary and expired-original-period
vectors are deterministic. The source DTO reuses the existing reference-only
delivery envelope, but is separate from the strict v2 source model. Dispatch is
not changed and a new schema cannot fall through the old runtime as a schedule.

## Resolved Storage Fit

| Concern | Decision |
|---|---|
| Policy persistence before submission | Store typed owner-only `template_definition.handler_policy` in the existing immutable `eos_ea_doc_definition` JSON; no new table/column. |
| Policy immutability | Existing template/definition digest includes the normalized snapshot; the existing database definition trigger rejects UPDATE/DELETE. A changed policy requires another definition identity/version. |
| Ordinary user input | Only original document/revision/hash, target IDs/minutes and mandatory reason. Policy, actor, company and authority are not request fields. |
| Renderer/catalog contract | A separate cancellation-only `LEAVE_CANCELLATION_TARGETS` control is candidate metadata. Existing templates keep their original root keys/controls; new control or owner metadata on an old type is denied. |
| Catalog registration | Append the cancellation entry to the existing governed extensions. The frozen 46-item base and its default candidate seed remain unchanged. |
| Activation | DESIGN_CANDIDATE -> REVIEWED -> ADMITTED_INACTIVE is possible; ACTIVE is explicitly denied even after clearing blockers. Public HR publication DTOs, OA profiles, installed dispatch and renderer are not widened. |
| Approval policy | Typed snapshot binds its real approval-policy ID to definition `approval_policy_ref`; the separate runtime policy version/hash and selected line are bound in preview/authority. |
| Original leave | Retain the v2 authority/receipt and original RESERVE/USE rows. No positive backfill, legacy-to-v2 conversion or entitlement ADJUST is used. |
| Compensation | Reuse HR receipt and leave-event tables plus prior-event references; append one RELEASE/USE_REVERSAL pair for each original target. |
| Subsequent execution | EOS producer is I.2; HR cumulative/month-lock/net-evidence application is I.3; public UI/recovery and reviewed deployment admission are I.4. |

The catalog root extension is deliberately scoped to `HR.LEAVE.CANCEL`. It is
not an unrestricted metadata dictionary or permission to activate an arbitrary
handler. Actual PostgreSQL proves the normalized policy round-trip and existing
definition immutability, not independent approval or a usable public entry.

## Additive Migration And Readiness

New migration:
[`2710_hr_leave_cancellation_contract.sql`](../../database/nex-hr/migrations/2710_hr_leave_cancellation_contract.sql).
Its slot was selected after inventory head 2709. The upgrade/replay test finds
this migration in the current inventory, stages its predecessors and derives
the pending suffix; it does not freeze the growing inventory's last head/count.

The migration:

- extends operation admission with CANCEL, rejecting its use under legacy/v2/
  entitlement schemas;
- admits only the new cancellation schema with matching operation, handler,
  scope, effect/case/revision/hash and proven entitlement-period fields;
- extends the existing ledger CHECK with USE_REVERSAL, while retaining the
  existing v2 and entitlement branches and their protection;
- binds new cancellation ledger rows to the receipt's exact target event ID,
  quantity, effective date, prior RESERVE/USE and same-scope original v2 receipt;
- rejects USE_REVERSAL funded by an ordinary v2/legacy receipt;
- uses a deferred receipt constraint trigger to require every compensation pair
  in the same transaction; missing either entry rolls back the receipt and rows;
- retains all existing immutable triggers and adds no table or queue.

The HR runtime required-migration list also includes 2710. Readiness cannot
silently admit an old schema. No existing public `_test` or `_dev` schema was
migrated in this Slice; staged upgrade verification uses generated schemas only.

These constraints protect row shape/reference/atomicity, not a human authority
provider. They do not replace I.2's EOS terminal cumulative check or I.3's HR
cumulative conservation/month lock, signature/source read, day projection or
fresh current authorization. No runtime balance formula is activated here.

## Verification

| Verification | Result |
|---|---|
| New typed/catalog focused regression | 85 passed; `reports/quality/w80-ca00za9i1-contracts-r7.xml` |
| New shared contract coverage | 100% statement / 100% branch; `w80-ca00za9i1-contract-coverage-r7.json` |
| Actual HR/EOS PostgreSQL constraint/storage probes | 16 passed, no skips; `w80-ca00za9i1-postgres-r3.xml` |
| Existing data preservation | Pre-existing v2 receipt/event JSON and semantic hashes unchanged across upgrade/reconnect; no new table; old immutable trigger definitions unchanged |
| Negative database probes | Missing pair, wrong schema/scope/kind/quantity/date/prior/identity and unauthorized reversal source reject with zero partial rows |
| HR strict owner Gate | 754 passed, no skips; 5/5 commands, 146.489s; 99.615653% statement / 98.574822% branch against 98%/96% |
| HR Gate receipts | `w80-ca00za9i1-nex-hr-r3.gate.json` and `.coverage.json`; R3 includes the final inventory-derived upgrade fixture |
| EOS owner Gate | 3,808 passed / 92 existing opt-in skipped; 5/5 commands, 510.876s; 96.739901% statement / 94.070673% branch against 95%/94% |
| EOS Gate receipts | `w80-ca00za9i1-nex-eos-r1.gate.json` and `.coverage.json`; skipped historical PostgreSQL profiles are not installed proof |
| Ownership inventory | 2,134 files exactly once, zero missing/duplicate; `reports/quality/parallel/w80-ca00za9i1-ownership.json` |
| Public data boundary | All nine public row/index/trigger/migration snapshot hashes unchanged; `w80-ca00za9i1-db-r3.json` |
| Installed/OCI/Playwright/Full Gate | Not run; I.1 asserts only the contract/storage foundation, never activated cancellation |
| Source-bound evidence index | `reports/quality/w80-ca00za9i1-foundation-evidence-r1.json`; working-tree file/receipt hashes, not a clean exact-head or installed receipt |

Reports live under local ignored `reports/quality/`. Each actual probe verifies
database/role identity and removes its own generated schema. SQL input samples
exercise constraints only; they are not genuine OA decisions or owner-issued
cancellation authority. No public data seed, runtime grant or installed PASS is
manufactured. Production least privilege is not certified by local test roles.

Preserve failed attempts: initial focused R1 exposed three test-input issues;
R2 passed after canonical test ordering, independent copied targets and a new
definition identity for a new version. Initial PostgreSQL R1 exposed a new
PL/pgSQL CASE-parenthesization error; R2/R3 pass after fixing syntax without
changing constraints. HR R1's only failure was omitted 2710 runtime admission;
the required list was corrected and R2/R3 pass. The first coverage invocation
selected a filesystem filename as a module and collected no coverage; only the
subsequent dotted-module reports are valid coverage. No failed receipt is reused
as a PASS, threshold lowered, test excluded or partial coverage merged.

Ruff check passes for all seven changed Python files. Six files pass format
check; `persistence.py` retains an existing one-line formatter warning also
present at HEAD. Its only change is required migration admission, so unrelated
formatting is not mixed into this Slice. All 158 local documentation links
resolve and `git diff --check` passes.

## Handoff

I.2 may build the real owner-derived preview/draft/submit/approval/source path
using these contracts. It must not remove ACTIVE denial until I.3 materialization
and I.4 public/renderer/admission prerequisites are reviewed and complete. Existing
v2 source bytes, previous migrations, OpenAPI and immutable deployment locks are
unchanged. I.1 does not close A.9I, parent A.9 or Stage-B entry. No DGX request,
commit, push or production data mutation is included.
