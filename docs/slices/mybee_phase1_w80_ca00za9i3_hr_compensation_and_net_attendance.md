# W80-CA00Z-A.9I.3 HR Compensation And Net Attendance

- Date: `2026-12-29`.
- Status: `CLOSED_HR_OWNER_COMPONENT_I4_NEXT`.
- Source base: `78f7c0f7c8ef630c6bf96bac23ee2b6023f221e1` plus retained
  uncommitted I.1/I.2A/I.2 work and this additive HR implementation.
- Parent A.9: `NOT_GRANTED`; Stage B: `BLOCK`.
- Public cancellation catalog/facade/UI activation, installed acceptance and
  Repository Full Gate remain separate I.4-I.6 boundaries. No DGX, commit or
  push is performed by this Slice.

## Product Composition

The existing `VerifiedHrApprovalEffectService`, EOS signed owner source GET,
`SqlAlchemyApprovalEffectStore`, receipt table and leave ledger are reused.
`effect_sources.decode_effect_source` explicitly dispatches exact v2 or
`eos.hr-leave-cancellation.v1`; unknown schemas fail closed, never fall back.
Common delivery/ACK contracts and old v2 authority bytes remain unchanged.

The HR consumer independently re-reads original applied v2 receipts,
RESERVE/USE events and proven entitlement opening in its own transaction.
It reuses I.2A's `read_originals` kernel without manufacturing a fresh basis
observation or borrowing EOS's cumulative counter. Original hashes, company,
employee, leave class, original period, receipt identity and ledger semantics
must match the immutable cancellation authority.

One cancellation stores one receipt and all target RELEASE/USE_REVERSAL pairs
atomically. Positive amounts, deterministic IDs, exact prior-event references
and effective dates come from the frozen authority, not the delivery clock.
Separate requests cannot exceed an original USE under the HR ledger scope lock.
Every effective-date boundary checks available, reserved, usable and net-used
conservation. Original-period restoration never opens next-year entitlement.

Exact replay validates stored receipt and the complete compensation batch,
returns the original ACK and does not reapply. A new delivery after month close
requires explicit reopen. Existing exact applied replay remains valid after
close; historical source validation does not resurrect current human authority.

## Month And Derived-Evidence Boundary

The existing attendance-month advisory-lock primitive is extracted and reused.
New cancellation and original v2 LEAVE delivery acquire affected month locks
in chronological order **before** the employee/class ledger lock. Daily
reconciliation and month close already use that same month primitive.
Non-calendar close overlap is rejected rather than treated as an open month.
Entitlement ISSUE/ADJUST keeps its existing ledger-only lock and acquires no
later month lock. No new process, table or queue is introduced.

Validated cancellation receipts and full compensation batches are required
for both balance reads and day evidence. Net USE retains original identity,
original semantic hash and deterministic cancellation lineage, including a
zero-minute row after full cancellation. No cancellation changes stored USE
or supplies invented work/access evidence. Cancellation without adequate
presence remains unresolved in the newly appended day revision.

Locking alone cannot prevent close from using a day derived before a later
committed cancellation. Additive migration
`2711_hr_leave_cancellation_day_binding` therefore extends the **existing**
immutable day-revision table with nullable `leave_effect_set_hash` and adds
two supporting receipt/event lookup indexes. NULL identifies a pre-binding
revision; no old row, close or capacity snapshot is backfilled/updated.
The existing immutable triggers cover the new column. New day revisions bind
their validated leave set; month preview/close rejects affected stale days with
`PERIOD_LEAVE_EVIDENCE_STALE` until reconciliation appends a fresh revision.
Days without cancellation retain old replay compatibility.

This is an internal persistence extension, not a new public DTO/operation or
permission. Existing immutable OpenAPI/admission/compatibility artifacts are
preserved. A deployment must admit migration 2711 before using the new writer;
installed image/config/activation reconciliation is not claimed here.

## Verification And Evidence

- Unit arithmetic/corruption vectors: 36 pass; combined with the updated SQL
  query contracts, 54 pass. SQLite inputs are explicitly
  component fault vectors, not approval authority or concurrency evidence.
- Existing v2/basis regression: 35 pass before the full owner Gate.
- Actual OA/WC/EOS/HR PostgreSQL R2: five pass; final R3: **six pass** with
  first-apply after original-period expiry added. Covers independently approved
  partial/full/multi-date compensation, concurrent exact replay, reconstructed
  consumer ACK replay, atomic rollback after a later target insert, closed-month
  refusal, explicit reopen, stale-day refusal and immutable previous snapshots.
- Both the owner Gate and final PostgreSQL rerun include first-apply after
  original-period expiry. Current-year restoration/carry-forward is not synthesized.
- Positive authority is produced by owner commands, actual OA/EOS organization
  resolution and WC decisions. Cancellation source reads use real loopback TLS
  and signed service tokens. Inherited component HTTP legs/test configuration
  are not reported as installed PKI/public AE/browser acceptance.
- Public database snapshots are unchanged before/after actual PostgreSQL R1/R2/R3.
  Final R3 records 24 schema-cleanup observations, all zero residue, through the
  existing fixture's migration/replay/identity and cleanup assertions.
- R1 failure evidence remains: concurrent tests improperly shared an injected
  HTTP transport pool, letting one request close another's connection. The
  test source now gives each real TLS request its own pool. No business policy,
  timeout, threshold or production trust was weakened.
- Strict HR owner Gate R2: **841 passed, zero skipped, 5/5 commands PASS**.
  Statement **99.5009357455%**, branch **98.3539094650%** retain 98%/96%.
  Contracts: 313 schemas, 325 positive examples, 262 negative examples and
  11 OpenAPI documents pass. Transition/product dependency audits have zero
  findings. Nine public database snapshots remain unchanged.
- Gate R1's single failure was an existing SQL query-contract test with one
  fewer answer than the new explicit cancellation read. Its missing answer
  and schema/bound assertions were added; no product behavior was bypassed.
  The failed receipt and coverage are retained alongside the passing R2.
- Test ownership: 2,145 files, zero resolved missing/duplicate assignments.
  Both new top-level HR test files participate in the ordinary owner Gate.
- Final frozen source/evidence receipt:
  `reports/quality/w80-ca00za9i3-evidence-r1.json`; source inventory R2 is kept
  separately from earlier R1. All 6,119 inventoried rg-visible inputs across the
  seven product/test/contract roots remain unchanged; 15 admission/compatibility
  files in that predecessor inventory are independently byte-compared. This is
  an explicitly bounded inventory, not a count of every historical lock.
  Existing typed/source/admission regression additionally passes **128 cases**.
  No earlier I.1/I.2A/I.2 admission/lock is rewritten.

Private local evidence uses `reports/quality/w80-ca00za9i3-*` and preserved
`w80-ca00za9h4c-i3-*.log` files. Reports are ignored, restricted artifacts;
credentials, raw logs and generated screenshots are not committed.

## Resume Boundary

After strict HR Gate PASS, resume **I.4** public cancellation selection/review,
explicit recovery, OA profiles and versioned contract admission. Do not mark
parent requirement 9, A.9 or Stage B accepted on owner-component proof alone.
I.5 still owns the expanded cancel/close/adjust/original-delivery concurrency
matrix; I.6 owns reused installed public/signed worker, browser and Full Gate.
