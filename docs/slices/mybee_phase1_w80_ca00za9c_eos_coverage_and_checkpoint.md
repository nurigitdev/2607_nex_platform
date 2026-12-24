# W80-CA00Z-A.9C EOS Coverage And Checkpoint Reconciliation

- Date: `2026-12-24`
- Status: `IN_PROGRESS_CHECKPOINT_CONTRACT_BASELINE_RECONCILIATION_REQUIRED`
- Code/test baseline: `f8633a894ac6f5a5369c2a4a9142ef9a57f7cd08`
- Parent `.9C`: `OPEN`; `.9D` entry is not admitted by this attempt.
- Parent A.9 installed acceptance and Stage-B entry remain blocked.

## Scoped Changes

Added 64 EOS component tests over the existing HR terminal-effect observer,
effect-source reader, HTTP transport, outbox and employee/workforce owner APIs.
They cover forbidden authority template inputs, operation/date/quantity errors,
missing/inactive employee and company/decision mismatches, malformed source and
database failures, service admission, missing dependencies, exact ACK binding,
sanitized error codes, retry/BLOCKED state, optimistic conflict and rollback.
Component doubles inject faults at dependency seams; they do not mint installed
authority or change product behavior. No product source, migration, threshold,
coverage exclusion or test selector was changed in this follow-up.

The first complete EOS Slice run measured statement `96.7281%` and branch
`94.1140%`, above its unchanged `95%`/`94%` floors, but the test run failed:
`3619 passed`, `91 skipped`, `1 failed`. The failure was the old M.9D PostgreSQL
test using an unmigrated default schema without the new organization-history
tables. This measurement alone is **not** a Slice Gate PASS.

The M.9D test now reuses the existing verified-identity `owner_schema` helper:
current migrations and replay, product repository writes, engine reconnect,
index inventory and generated-schema cleanup. It no longer depends on public
schema migration or DELETE cleanup of shared business tables. Its repaired
actual PostgreSQL run passed. Reconnect is not a process/container restart.

Checkpoint inventory also found five stale repository ownership source digests
from the earlier HR expansion. Only those digests were reconciled after source
review. Execution classes, service owners and observed risks were unchanged;
none of the tests was moved to a weaker lane or omitted. The ownership runner
regression passed all 48 tests.

## Owner And Database Results

| Check | Result |
|---|---|
| New EOS boundary tests | 64 passed |
| Repaired M.9D actual PostgreSQL | 1 passed |
| Complete strict HR owner Gate plus related protected EOS/four-owner cases | 395 passed, no skips; 5/5 commands PASS |
| HR statement coverage | 99.17% (2037/2054), floor 98% |
| HR branch coverage | 98.33% (529/538), floor 96% |
| Final independent complete EOS Slice Gate | 3620 passed, 91 opt-in skips; 5/5 commands PASS |
| EOS statement coverage | 96.73% (33347/34475), floor 95% |
| EOS branch coverage | 94.11% (9146/9718), floor 94% |
| A.9A source audit | PASS, 17 bindings, zero issues; Stage B remains blocked |
| Ruff on changed tests and whitespace checks | PASS |

Runs overlap and must not be summed as distinct test totals. The protected run
verifies the real OA/WC/EOS/HR databases and expected roles. Migration inventories
are OA 24, WC 17, EOS 83 and HR 10. Final receipts record zero generated-schema
residue for every owner. No public/dev migrations or role changes were made.
The existing privileged HR test role is not least-privilege runtime acceptance.
HTTP bridges/component tokens remain explicitly different from signed installed
Compose, real network TLS, OCI and Web/Playwright acceptance.

The final independent EOS Gate passed in `512.387s` after the Checkpoint
completed, on the same code/test baseline. Its canonical profile includes the
multi-owner regressions prescribed by the existing service Slice runner and
enables the relevant PostgreSQL cases. Other opt-in protected smokes remain
explicitly skipped. This clears the EOS owner coverage blocker, not the failed
Checkpoint or the parent installed admission. No failed-run coverage was merged
into a PASS run.

## Two-Lane Checkpoint Result

Canonical wrapper: `scripts/quality/run_checkpoint_gate.sh`, parallel mode,
exactly two lanes. Run ID:
`w80-ca00za9c-checkpoint-f8633a89-20261224`.

- Result: **FAIL**, duration `1950.234s` (about 32m30s).
- Inventory: 1970 test files, zero resolved missing or duplicate assignments.
- Ten owner lanes finished: seven PASS; AE, WA and shared runtime FAIL.
- Failed tests: AE 19, WA 3, shared runtime 23; 45 total.
- Serial integration/repository lanes and final closure commands did not run
  after owner failure. No combined Checkpoint coverage or PASS receipt exists.
- Protected DB acceptance ran separately and serially before this Checkpoint;
  its opt-in flags/default DB URLs were not supplied to parallel owner lanes.
  Checkpoint skips are not substitutes for those separate protected receipts.

The EOS Checkpoint lane passed `3766` tests with `91` opt-in skips. Its unmerged
EOS scope measured `96.30%` statement / `93.08%` branch. That lane uses exact-once
ownership and excludes multi-owner tests assigned to serial integration; it is
not the canonical complete EOS Slice profile. Do not substitute it for the
independent owner Gate or invent the missing combined Checkpoint coverage.

## Blocking Findings

| Family | Failures | Observed Boundary |
|---|---|---|
| AE product package admission | 3 | MyBee's package declares HR, but independent AE expected-owner policy still has the prior eight-owner set; `MYBEE_PLATFORM_OWNER_SET_MISMATCH` blocks protected runtime composition/readiness |
| AE OpenAPI expectations | 11 | `1.7.0` pins disagree with admitted `1.8.0-w80-ca00za8`; an integer-only version parser rejects its suffix |
| Active operation/feature inventory | 4 | `/attendance` and `/attendance-operations` are absent from the feature surface; EOS operation count increased from 144 to 147 |
| Organization READ artifact admission | 1 | Y-B.7's strict whole-EOS-OpenAPI digest no longer matches the HR-extended owner contract |
| WA registry/trust tests | 3 | Fixed owner sets and last-element assertions assume WA remains the final owner/grant, which HR extension invalidates |
| Shared topology/Compose/trust | 23 | Current entrypoint count changed 21 -> 22; HR is missing from fake rendered inputs, historical Demo route validation drifts, and current owner counts remain pinned to eight |

The admission failure is not only an old assertion: protected AE composition
actually refuses the MyBee package. The immutable organization-read admission
lock must not be overwritten or made permissive just to pass this Gate.

## Recommended Resume Boundary

Use a separately reviewed **W80-CA00Z-A.9C-C: HR Owner Admission and Contract
Baseline Reconciliation** corrective boundary before retrying the Checkpoint:

1. Align the independent AE owner policy with the approved canonical service
   registry while retaining missing/extra-owner rejection.
2. Reconcile the AE version/compatibility contract and version-aware tests;
   retain negative contract-change assertions rather than dropping version checks.
3. Inventory HR attendance API-only surfaces explicitly, without activating new
   IA/NSL capabilities or modifying the historical W70 tool baseline.
4. Decide and publish a new immutable organization-read admission revision for
   the current EOS contract, with operation/schema equivalence evidence and
   explicit active references. Preserve old admission and artifact history;
   do not change `OPENAPI_HASH_STRICT` to bypass the failure.
5. Reconcile current topology, route and trust fixtures by identity; preserve
   historical Demo quarantine and verify missing-HR/extra-owner denial.
6. Run focused regressions, ownership admission and the complete two-lane
   Checkpoint again; close `.9C` only after its PASS, then resume `.9D`.

These policy/admission changes were not implemented implicitly inside coverage
hardening. Automated HR policy/import entitlements remain unadmitted; the
manual source established in A.9C-B is unchanged. Installed promotion, daily/UI
expansion, parent A.9 Full Gate and Stage-B admission are still later boundaries.
No DGX, Compose startup, OCI rebuild or Playwright journey ran in this attempt.

## Evidence

- `reports/quality/w80-ca00za9cc-eos.json` (initial failed run's coverage)
- `reports/quality/w80-ca00za9cc-eos-final.json` (final independent owner rerun)
- `reports/mybee/w80-ca00za9cc/eos-owner-final.xml`
- `reports/mybee/w80-ca00za9cc/eos-slice-gate.json`
- `reports/quality/w80-ca00za9cc-hr.json`
- `reports/mybee/w80-ca00za9cc/hr-slice-gate.json`
- `reports/mybee/w80-ca00za9cc/protected-owner-regression.xml`
- `reports/mybee/w80-ca00za9cc/eos-legacy-postgres.xml`
- `reports/mybee/w80-ca00za9cc/source-contract-audit.json`
- `reports/quality/parallel/w80-ca00za9c-checkpoint-f8633a89-20261224/checkpoint.json`
- Per-owner `evidence.json`, `junit.xml`, `stdout.log` and `coverage.json` in that run.

Do not replace the failed Checkpoint receipt with focused successes. A future
rerun must have a new run ID and preserve this failed baseline for comparison.
