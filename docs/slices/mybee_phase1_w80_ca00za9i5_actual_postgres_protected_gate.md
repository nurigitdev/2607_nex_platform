# W80-CA00Z-A.9I.5 Actual PostgreSQL Protected Gate

- Date: `2026-12-29`.
- Status: `CLOSED_PROTECTED_OWNER_COMPONENT`; A.9 remains `NOT_GRANTED`, Stage B `BLOCK`.
- Product baseline: `dd5b9e2e`; I.1-I.4 remain committed and unchanged.
- Scope: actual OA/WC/EOS/HR isolated-schema component acceptance, not installed
  Compose/browser acceptance and not a Repository Full Gate.

## Reuse And Productization Boundary

Reuse the existing I.2 four-owner fixture, OA current authorization, WC
independent organizational approval and HR consent, EOS immutable source/outbox,
signed TLS source reads, HR compensation and month/ledger locks. Add no product
handler, migration, table, queue, process, grant or admission version.

The new [I.5 tests](../../tests/test_nex_hr_mybee_w80_ca00za9i5_postgres.py)
use actual owner commands/decisions for authority, not SQL-authored approval or
receipt fixtures. The fixture's in-process OA/WC adapters and test browser tokens
remain component-only. I.4 public AE/TLS coverage is re-executed in the combined
matrix; it is not relabelled as installed OA session/PKI acceptance.

I.1's isolated SQL constraint/trigger probes are storage tests only. Their
synthetic rows never authorize a positive leave cancellation. PostgreSQL SELECT
is used for lock observations and before/after evidence; schema migration and
cleanup are isolated operational actions, not business-state mutation shortcuts.

## Protected Matrix

| Invariant | Executable proof |
|---|---|
| Cancel versus close, both orders | I.5 `test_actual_cancel_versus_month_close_is_serialized`: cancellation first invalidates old day evidence; close first rejects compensation without ledger mutation |
| Cancel versus entitlement debit, both orders | I.5 `test_actual_cancel_versus_entitlement_debit_conserves_balance`: cancellation-first permits the now-covered debit; debit-first is refused, with no failed adjustment receipt/event |
| Original delivery replay versus cancel, both orders | I.5 `test_actual_original_redelivery_and_distinct_cancellations_do_not_duplicate`: applied original is immutable, two independently approved partial sources total at most the original; concurrent exact deliveries return one ACK |
| Real DB serialization, not scheduling luck | Each I.5 race pauses only after the actual advisory lock; SELECT of `pg_blocking_pids()` must prove the contender is blocked before release |
| Abrupt process loss after commit, before ACK | I.5 `test_actual_process_loss_after_commit_and_fresh_process_exact_replay`: spawned process exits 73 after commit, then two new processes with new engines/sessions and signed source reads return identical ACKs and unchanged rows |
| Distinct over-cancellation, including undelivered sources | Re-executed I.2 `test_actual_distinct_cancellations_serialize_and_count_undelivered` |
| Atomic multi-date rollback | Re-executed I.3 `test_actual_multiday_second_insert_failure_rolls_back_all`, plus I.2 transaction rollback and I.1 deferred DB constraint probes |
| Full/partial, multi-date, expired original period | Re-executed I.3 signed compensation vectors; restoration never becomes a new-year entitlement |
| Explicit reopen and stale day evidence | Re-executed I.2A/I.3 close/reopen/net-day tests, retaining old immutable closes and snapshots |
| Public review/submit, mandatory independent consent | Re-executed I.4 public AE test and I.2 pending/rejected/SoD tests |
| ACK loss, bounded block, explicit redrive | Re-executed I.4 public recovery: APPLIED differs from PUBLISHED, same event/hash and lifetime attempts/history survive recovery |
| Cross-tenant/company, current OA revocation | Re-executed I.2A read-only/cross-scope/current-OA tests, I.2 current-OA denial and I.4 retry-scope revocation |
| Schema/trigger/v2 replay compatibility | Re-executed I.1 storage matrix; no changes to admitted contracts or previous immutable files |
| Zero residue | Existing fixtures assert every isolated schema is dropped; local orchestration also compares all nine public inventories, public row digests and non-system schema lists before/after |
| HR quality floor | Clean canonical HR owner Slice Gate, at least 98% statement / 96% branch, without new exclusions or supplemental coverage merging |

The original-delivery race is a redelivery of an already applied original. It
does not pretend that cancellation authority can be granted before its original
is applied. The I.2A pending/partial-original cases cover that separate refusal.
Ledger/month locks and all owner validations run unmodified. Test instrumentation
only delays a real acquired lock; it never replaces a lock, authority or result.

## Verification Ledger

The protected matrix and clean HR owner Gate pass. Preserve each attempt's
write-once private log, JUnit receipt and DB observation.

- Focused r1: 3 PASS / 4 test-harness failures. Month ordering and fresh-process
  recovery passed. A thread-local observer did not follow public API execution
  across AnyIO threads; original redelivery used a reference instead of the
  existing typed delivery envelope. Both were corrected in the tests only.
- Use `ContextVar` propagation for the observer and the existing
  `HrEffectDelivery` model for original delivery; do not weaken product checks.
- `reports/quality/w80-ca00za9i5-focused-r2.xml`: 7 PASS, no skips; all six actual
  PostgreSQL lock orderings and the post-commit process-loss/replay case pass.
- `reports/quality/w80-ca00za9i5-matrix-r1.xml`: 41 PASS, no skips, including
  re-executed I.1-I.4 constraints, authority, approval, transport and recovery.
- Corresponding `.db.json` receipts: all nine public inventory hashes, public
  row digests and non-system schema lists unchanged; fixtures assert isolated
  schema removal. No public schema/data mutation is performed.
- `reports/quality/w80-ca00za9i5-nex-hr-r1.gate.json`: canonical HR owner Gate
  5/5 PASS, 867 tests passed and no skips. Statement **99.483440%**, branch
  **98.387097%**, retaining the 98% / 96% thresholds. Existing exclusions are
  unchanged; no supplemental coverage is merged. The new seven cases execute
  again through the normal HR owner namespace.
- The Gate also passes contract validation (313 schemas / 325 examples / 262
  negative examples / 11 OpenAPI specifications), transition audit (zero
  findings) and demo/product dependency audit (zero findings).
- `reports/quality/w80-ca00za9i5-closure-r1.json` checks the actual JUnit totals,
  all six observed lock orderings, abrupt exit plus two fresh-process replays,
  owner Gate thresholds and nine-DB zero-residue observations. It binds the six
  PostgreSQL source modules and receipt/log bytes by SHA-256. Product paths
  (`services`, `database`, `contracts`, `domains`, `deployment`) are unchanged
  from `dd5b9e2e`; new tests/docs are uncommitted, not a clean installed release.
- Ruff lint/format checks and `git diff --check` pass. Existing non-blocking
  Starlette/httpx and SQLite-adapter warnings remain; checks are not weakened.

## Reproduction And Remaining Boundary

Use the existing dedicated `nex_*_test` identities/environment resolver, never
development databases or credentials embedded in committed files. Set
`NEX_MYBEE_W80_CA00ZA9I{1,2A,2,3,4,5}_POSTGRES=1` and run the I.1/I.2A/I.2/I.3/
I.4/I.5 PostgreSQL modules with ordinary pytest. The new module is automatically
owned by the canonical HR Gate through `test_nex_hr_*.py`.

For strict owner coverage, also enable the existing A.9/9CB/9D PostgreSQL-smoke
flags and run the canonical Slice Gate with these arguments:

```bash
.venv/bin/python scripts/quality/run_tiered_quality_gate.py slice \
  --service nex-hr --statement-min 98 --branch-min 96 \
  --report-path reports/quality/w80-ca00za9i5-nex-hr-r1.coverage.json
```

Use unique `COVERAGE_FILE`, report and log paths and preserve failed attempts.

I.6 still owns current-source OCI/Compose, installed signed grants and real OA
sessions, numbered Playwright/DEBUG evidence, explicit recovery and Repository
Full Gate. No DGX call, installed PASS, parent closure, commit or push is claimed
by this protected component closure. Proceed next to I.6, not Stage B.
