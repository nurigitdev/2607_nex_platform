# W80-CA00Z-A.9C-A HR Entitlement Contract And Coverage Hardening

- Date: `2026-12-24`
- Status: `CONTRACT_DEFINED_HR_COVERAGE_ACCEPTANCE_PASSED`
- Contract: [A.9C-A v1.0](../transition/MyBee_Phase1/NeX_MyBee_W80_CA00Z_A_9C_A_Leave_Entitlement_Authority_and_HR_Coverage_Hardening_v1.0.md)
- Entitlement API/runtime activation: `NOT_IMPLEMENTED_NOT_ADMITTED`

This is the dated contract/coverage-only record. Subsequent
[A.9C-B](mybee_phase1_w80_ca00za9c_b_entitlement_api.md) implements the manual
ISSUE/ADJUST API, authority source and period-bound consumption. It supersedes
the API-pending state above for that manual variant without changing these
historical coverage figures or claiming installed activation.

## Execution Order

1. Define separate HR entitlement issuance/adjustment authority and storage fit.
2. Cover API admission, denied caller, missing dependencies and typed errors.
3. Cover schedule/event/day/monthly validation, replay and authority boundaries.
4. Verify persistence errors, actual PostgreSQL, effect rollback and isolation.
5. Execute HR owner Gate at statement `98%` / branch `96%`; record full results.

No test source is excluded and no threshold is lowered. Synthetic component
receipts do not authorize installed credits. Parent `.9C` remains open pending
entitlement implementation and EOS coverage; no Checkpoint/Full Gate is claimed.

## Actual Results

The whole HR owner namespace (15 test files), not only the new tests, was run
with protected HR PostgreSQL enabled and the explicit stricter thresholds.

| Measure | Prior A.9C Protected Run | A.9C-A Run | Acceptance |
|---|---|---|---|
| Statement | `84.81%` | `98.87%` (`1842/1863`) | at least `98%` |
| Branch | `67.73%` | `97.61%` (`490/502`) | at least `96%` |
| Tests | `109 passed` | `335 passed`, no skips | PASS |
| Owner Slice Gate | FAIL | `5/5` commands PASS | PASS |

The final Gate completed in `37.398s`. A separate final protected regression
passed `34` tests without skips: the four new HR PostgreSQL tests, the existing
actual OA/WC/EOS/HR effect test, and A.9/A.9A contract/admission guards. These
overlap owner tests and are not an additional distinct-test total. All four
owner generated-schema residue properties are zero.

This is PostgreSQL-enabled coverage, not a claim that skipping database tests
has the same coverage. Common Gate defaults/other service thresholds are
unchanged; the explicit stricter invocation below is the HR hardening receipt.
No production source, migration, coverage exclusion, test ownership selector,
fixture authority bypass or assertion suppression was needed. All new tests
use the existing top-level `test_nex_hr_*` owner namespace.

API tests cover admission, forbidden caller, missing dependencies, typed failure
and normal response for every current HR route. Semantic tests cover invalid
identities/dates/quantities, immutable replay, changed-command conflict, missing
workforce, scope/freshness/hash denial, missing evidence, close/reopen state,
pagination and minimized projections. Existing legacy receipt tests are clearly
component compatibility, not authenticated installed authority.

Actual HR PostgreSQL adds calendar/policy/assignment conflicts, source/mapping/
event/day/close rollback, repository projections and duplicate effect delivery.
Four new PostgreSQL tests pass; the existing six protected HR tests also run in
the owner Gate. Tests create/migrate/replay and remove only generated test
schemas through the existing verified-identity fixture. No public/dev business
rows or DB roles are altered. Eight concurrent deliveries persist one effect,
and reconnect returns the same ACK. Reconnect is not a container restart.

The remaining uncovered lines include intentionally unadmitted positive leave
consumption and a few storage/error alternatives. They were not hidden or
artificially executed by minting legacy credits or disabling conservation.
Passing coverage does not admit these product paths.

## Reports And Reproduction

```bash
export NEX_MYBEE_W80_CA00ZA9_POSTGRES_SMOKE=1
# Supply NEX_HR_TEST_DATABASE_URL through the local secret environment.
export COVERAGE_FILE=reports/quality/w80-ca00za9ca-hr.coverage
.venv/bin/python scripts/quality/run_tiered_quality_gate.py slice \
  --service nex-hr --statement-min 98 --branch-min 96 \
  --report-path reports/quality/w80-ca00za9ca-hr.json
```

- Coverage: `reports/quality/w80-ca00za9ca-hr.json`
- Preserved owner Gate receipt: `reports/mybee/w80-ca00za9ca/hr-slice-gate.json`
- Generic latest receipt: `reports/quality/slice-latest.json`
- New PostgreSQL tests: `reports/mybee/w80-ca00za9ca/postgres.xml`
- Final protected owner/contract regression: `reports/mybee/w80-ca00za9ca/postgres-owner-contract-regression.xml`
- New/changed Python Ruff and `git diff --check`: PASS.

The generic Gate receipt is updated by future Slice Gate runs; its preserved
copy, the scoped coverage report and this dated record retain these results.
Nonblocking Starlette/httpx and SQLite adapter warnings remain. No DGX,
Playwright, Compose/OCI activation or Repository Full Gate was performed.

## Next Decision

Review the entitlement contract, then implement its owner-authorized
ISSUE/ADJUST and source-schema admission. The current runtime still rejects
unproven credits. Resume positive leave PostgreSQL acceptance and EOS branch
coverage before closing `.9C` and running its planned two-lane Checkpoint.
